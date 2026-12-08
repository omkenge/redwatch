"""Shared monitoring engine orchestrating collectors, processing, and exporters."""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

from redwatch.config.schema import RedWatchConfig
from redwatch.core.interfaces import (
    BaseCollector,
    BaseExporter,
    CollectorContext,
)
from redwatch.core.models import (
    CollectionResult,
    CollectorStatus,
    EngineRunSummary,
    ExportResult,
    MetricRecord,
    MetricUnit,
    RecordType,
)
from redwatch.core.registry import CollectorRegistry, ExporterRegistry
from redwatch.processing.pipeline import ProcessingEngine
from redwatch.utils.errors import RedWatchError
from redwatch.utils.logging import get_correlation_id, get_logger, set_correlation_id
from redwatch.utils.redaction import redact_secrets

logger = get_logger("core.engine")


class MonitoringEngine:
    """Orchestrates Redshift collection, processing, and export across all deployment modes."""

    def __init__(
        self,
        *,
        config: RedWatchConfig,
        collector_registry: CollectorRegistry,
        exporter_registry: ExporterRegistry,
        processing_engine: ProcessingEngine | None = None,
        collector_deps: Mapping[str, dict[str, Any]] | None = None,
        exporter_deps: Mapping[str, dict[str, Any]] | None = None,
    ) -> None:
        self._config = config
        self._collector_registry = collector_registry
        self._exporter_registry = exporter_registry
        self._processing = processing_engine or ProcessingEngine(config.alerts)
        self._collector_deps = dict(collector_deps or {})
        self._exporter_deps = dict(exporter_deps or {})
        self._last_run_at: dict[str, float] = {}

    def build_context(self, collector_name: str) -> CollectorContext:
        """Build execution context for a specific collector."""
        collector_cfg = getattr(self._config.collectors, collector_name, None)
        settings = collector_cfg.model_dump() if collector_cfg is not None else {}
        return CollectorContext(
            cluster_id=self._config.redshift.target_id,
            database=self._config.redshift.database,
            region=self._config.aws.region,
            deployment_type=self._config.redshift.type,
            environment=self._config.project.environment,
            account_id=self._config.aws.account_id,
            settings=settings,
        )

    def _is_due(self, collector_name: str, *, force: bool, now_mono: float) -> bool:
        if force:
            return True
        collector_cfg = getattr(self._config.collectors, collector_name, None)
        interval = getattr(collector_cfg, "interval_seconds", 300)
        last = self._last_run_at.get(collector_name)
        if last is None:
            return True
        return (now_mono - last) >= interval

    def _run_collector(
        self, collector: BaseCollector, context: CollectorContext
    ) -> CollectionResult:
        start = time.monotonic()
        try:
            collector.validate(context)
            raw = collector.collect(context)
            records = collector.transform(raw, context)
            elapsed = round(time.monotonic() - start, 4)
            logger.info(
                "Collector completed",
                extra={
                    "collector": collector.name,
                    "cluster_id": context.cluster_id,
                    "record_count": len(records),
                    "duration_seconds": elapsed,
                },
            )
            return CollectionResult(
                collector=collector.name,
                status=CollectorStatus.SUCCESS,
                records=records,
                duration_seconds=elapsed,
            )
        except RedWatchError as exc:
            elapsed = round(time.monotonic() - start, 4)
            safe_err = redact_secrets(str(exc))
            logger.error(
                "Collector failed with RedWatchError",
                extra={
                    "collector": collector.name,
                    "cluster_id": context.cluster_id,
                    "error_code": exc.error_code,
                    "error": safe_err,
                },
            )
            return CollectionResult(
                collector=collector.name,
                status=CollectorStatus.FAILED,
                duration_seconds=elapsed,
                error_message=safe_err,
                error_code=exc.error_code,
            )
        except Exception as exc:  # noqa: BLE001
            elapsed = round(time.monotonic() - start, 4)
            safe_err = redact_secrets(str(exc))
            logger.exception(
                "Collector failed unexpectedly",
                extra={"collector": collector.name, "cluster_id": context.cluster_id},
            )
            return CollectionResult(
                collector=collector.name,
                status=CollectorStatus.FAILED,
                duration_seconds=elapsed,
                error_message=safe_err,
                error_code="UNEXPECTED_ERROR",
            )

    def _health_metrics_for_collection(
        self,
        result: CollectionResult,
        context: CollectorContext,
        ts: datetime,
    ) -> list[MetricRecord]:
        healthy_val = (
            1.0
            if result.status in {CollectorStatus.SUCCESS, CollectorStatus.PARTIAL}
            else 0.0
        )
        dims = {
            "ClusterId": context.cluster_id,
            "Environment": context.environment,
            "Database": context.database,
            "Collector": result.collector,
        }
        return [
            MetricRecord(
                deployment_type=context.deployment_type,
                account_id=context.account_id,
                region=context.region,
                cluster_id=context.cluster_id,
                database=context.database,
                collector=result.collector,
                metric_name="collector_health",
                metric_value=healthy_val,
                unit=MetricUnit.COUNT,
                timestamp=ts,
                dimensions=dims,
                metadata={"status": result.status.value, "error_code": result.error_code},
                record_type=RecordType.METRIC,
            ),
            MetricRecord(
                deployment_type=context.deployment_type,
                account_id=context.account_id,
                region=context.region,
                cluster_id=context.cluster_id,
                database=context.database,
                collector=result.collector,
                metric_name="collector_duration_seconds",
                metric_value=result.duration_seconds,
                unit=MetricUnit.SECONDS,
                timestamp=ts,
                dimensions=dims,
                record_type=RecordType.METRIC,
            ),
        ]

    def _enabled_exporters(self) -> list[BaseExporter]:
        exporters: list[BaseExporter] = []
        exp_cfg = self._config.exporters
        mapping = (
            ("cloudwatch", exp_cfg.cloudwatch.enabled),
            ("s3", exp_cfg.s3.enabled),
            ("prometheus", exp_cfg.prometheus.enabled),
        )
        for name, enabled in mapping:
            if not enabled:
                continue
            if name not in self._exporter_registry:
                logger.warning(
                    "Exporter enabled in config but not registered",
                    extra={"exporter": name},
                )
                continue
            kwargs = self._exporter_deps.get(name, {})
            exporters.append(self._exporter_registry.get(name, **kwargs))
        return exporters

    def run_once(
        self,
        *,
        collectors: Sequence[str] | None = None,
        force: bool = True,
        previous_total_storage_gb: float | None = None,
        correlation_id: str | None = None,
    ) -> EngineRunSummary:
        """Execute one full collection -> processing -> export cycle."""
        cid = set_correlation_id(correlation_id) if correlation_id else get_correlation_id()
        started_at = datetime.now(UTC)
        now_mono = time.monotonic()

        target_names = (
            list(collectors) if collectors is not None else self._config.collectors.enabled_names()
        )
        collection_results: list[CollectionResult] = []
        collected_records: list[MetricRecord] = []

        for cname in target_names:
            if cname not in self._collector_registry:
                logger.warning("Skipping unregistered collector", extra={"collector": cname})
                collection_results.append(
                    CollectionResult(
                        collector=cname,
                        status=CollectorStatus.SKIPPED,
                        error_message=f"Collector '{cname}' is not registered",
                    )
                )
                continue

            if not self._is_due(cname, force=force, now_mono=now_mono):
                collection_results.append(
                    CollectionResult(collector=cname, status=CollectorStatus.SKIPPED)
                )
                continue

            context = self.build_context(cname)
            deps = self._collector_deps.get(cname, {})
            collector = self._collector_registry.get(cname, **deps)
            result = self._run_collector(collector, context)
            self._last_run_at[cname] = now_mono
            collection_results.append(result)
            collected_records.extend(result.records)
            collected_records.extend(
                self._health_metrics_for_collection(result, context, datetime.now(UTC))
            )

        processed = self._processing.process(
            collected_records,
            previous_total_storage_gb=previous_total_storage_gb,
        )

        export_results: list[ExportResult] = []
        total_exported = 0
        for exporter in self._enabled_exporters():
            try:
                exp_res = exporter.export(
                    processed.records,
                    violations=processed.violations,
                    metadata={"correlation_id": cid},
                )
                export_results.append(exp_res)
                if exp_res.success:
                    total_exported += exp_res.exported_count
            except Exception as exc:  # noqa: BLE001
                logger.exception(
                    "Exporter raised unhandled error", extra={"exporter": exporter.name}
                )
                export_results.append(
                    ExportResult(
                        exporter=exporter.name,
                        success=False,
                        exported_count=0,
                        error_message=redact_secrets(str(exc)),
                    )
                )

        finished_at = datetime.now(UTC)
        return EngineRunSummary(
            correlation_id=cid,
            started_at=started_at,
            finished_at=finished_at,
            cluster_id=self._config.redshift.target_id,
            deployment_type=self._config.redshift.type,
            collection_results=collection_results,
            export_results=export_results,
            violations=processed.violations,
            total_records_collected=len(collected_records),
            total_records_exported=total_exported,
        )
