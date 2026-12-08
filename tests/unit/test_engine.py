"""Unit tests for MonitoringEngine orchestration and failure isolation."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from redwatch.config import build_default_config
from redwatch.core import (
    BaseCollector,
    BaseExporter,
    CollectorContext,
    CollectorRegistry,
    CollectorStatus,
    ExporterRegistry,
    ExportResult,
    HealthCheckResult,
    MetricRecord,
    MetricUnit,
    MonitoringEngine,
    ThresholdViolation,
)
from redwatch.utils.errors import CollectorError


class _HealthyCollector(BaseCollector):
    name = "storage"

    def validate(self, context: CollectorContext) -> None:
        return None

    def collect(self, context: CollectorContext) -> list[dict[str, Any]]:
        return [{"total_gb": 50.0}]

    def transform(
        self,
        raw_data: list[dict[str, Any]],
        context: CollectorContext,
    ) -> list[MetricRecord]:
        return [
            MetricRecord(
                cluster_id=context.cluster_id,
                database=context.database,
                collector=self.name,
                metric_name="total_storage_gb",
                metric_value=float(raw_data[0]["total_gb"]),
                unit=MetricUnit.GIGABYTES,
            )
        ]


class _FailingCollector(BaseCollector):
    name = "workload"

    def validate(self, context: CollectorContext) -> None:
        raise CollectorError("Missing SELECT on SYS_QUERY_HISTORY", error_code="MISSING_PERM")

    def collect(self, context: CollectorContext) -> list[dict[str, Any]]:
        return []

    def transform(
        self,
        raw_data: list[dict[str, Any]],
        context: CollectorContext,
    ) -> list[MetricRecord]:
        return []


class _RecordingExporter(BaseExporter):
    def __init__(self, name: str = "cloudwatch", should_fail: bool = False) -> None:
        self.name = name
        self.should_fail = should_fail
        self.received: list[MetricRecord] = []

    def export(
        self,
        records: Sequence[MetricRecord],
        *,
        violations: Sequence[ThresholdViolation] = (),
        metadata: dict[str, Any] | None = None,
    ) -> ExportResult:
        if self.should_fail:
            raise RuntimeError("Simulated exporter failure")
        self.received.extend(records)
        return ExportResult(exporter=self.name, success=True, exported_count=len(records))

    def health_check(self) -> HealthCheckResult:
        return HealthCheckResult(component=self.name, healthy=True)


def test_engine_isolates_collector_and_exporter_failures() -> None:
    cfg = build_default_config()
    cfg.exporters.cloudwatch.enabled = True
    cfg.exporters.s3.enabled = True
    cfg.exporters.s3.bucket = "test-bucket"

    c_reg = CollectorRegistry()
    c_reg.register("storage", _HealthyCollector)
    c_reg.register("workload", _FailingCollector)

    cw_exp = _RecordingExporter(name="cloudwatch", should_fail=False)
    s3_exp = _RecordingExporter(name="s3", should_fail=True)
    e_reg = ExporterRegistry()
    e_reg.register("cloudwatch", lambda: cw_exp)
    e_reg.register("s3", lambda: s3_exp)

    engine = MonitoringEngine(config=cfg, collector_registry=c_reg, exporter_registry=e_reg)
    summary = engine.run_once(collectors=["storage", "workload"])

    assert summary.has_failures is True
    statuses = {r.collector: r.status for r in summary.collection_results}
    assert statuses["storage"] == CollectorStatus.SUCCESS
    assert statuses["workload"] == CollectorStatus.FAILED
    assert len(cw_exp.received) > 0
    exp_statuses = {e.exporter: e.success for e in summary.export_results}
    assert exp_statuses == {"cloudwatch": True, "s3": False}
