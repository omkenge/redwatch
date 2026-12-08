"""CloudWatch Metrics & Logs exporter for RedWatch."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from redwatch.config.schema import CloudWatchExporterConfig
from redwatch.core.interfaces import BaseExporter
from redwatch.core.models import (
    ExportResult,
    HealthCheckResult,
    MetricRecord,
    MetricUnit,
    RecordType,
    ThresholdViolation,
)
from redwatch.utils.errors import ExporterError, ThrottlingError
from redwatch.utils.logging import get_correlation_id, get_logger
from redwatch.utils.redaction import redact_secrets
from redwatch.utils.retry import RetryPolicy, retry_call

logger = get_logger("exporters.cloudwatch")

_ALLOWED_DIMENSIONS = frozenset({"ClusterId", "Environment", "Database", "Collector", "Schema"})

_UNIT_MAP: dict[MetricUnit, str] = {
    MetricUnit.COUNT: "Count",
    MetricUnit.SECONDS: "Seconds",
    MetricUnit.MILLISECONDS: "Milliseconds",
    MetricUnit.BYTES: "Bytes",
    MetricUnit.MEGABYTES: "Megabytes",
    MetricUnit.GIGABYTES: "Gigabytes",
    MetricUnit.PERCENT: "Percent",
    MetricUnit.NONE: "None",
}


class CloudWatchExporter(BaseExporter):
    """Publishes low-cardinality metrics to CloudWatch and detail events to CloudWatch Logs."""

    name = "cloudwatch"

    def __init__(
        self,
        *,
        config: CloudWatchExporterConfig,
        region: str,
        cw_client: Any | None = None,
        logs_client: Any | None = None,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        self._config = config
        self._region = region
        self._cw = cw_client or boto3.client("cloudwatch", region_name=region)
        self._logs = logs_client or boto3.client("logs", region_name=region)
        self._retry_policy = retry_policy or RetryPolicy()

    def _sanitize_dimensions(
        self,
        dims: dict[str, str],
        seen_schemas: set[str],
    ) -> list[dict[str, str]]:
        cw_dims: list[dict[str, str]] = []
        for k, v in dims.items():
            if k not in _ALLOWED_DIMENSIONS or not v:
                continue
            if k == "Schema":
                if (
                    v not in seen_schemas
                    and len(seen_schemas) >= self._config.max_schema_dimensions
                ):
                    continue
                seen_schemas.add(v)
            cw_dims.append({"Name": k, "Value": v[:255]})
        return cw_dims[:30]

    def _invoke_retryable(self, op_name: str, fn: Any) -> Any:
        def _call() -> Any:
            try:
                return fn()
            except ClientError as exc:
                code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
                msg = str(exc.response.get("Error", {}).get("Message", str(exc)))
                if code in {"Throttling", "ThrottlingException", "TooManyRequestsException"}:
                    raise ThrottlingError(f"CloudWatch {op_name} throttled: {msg}") from exc
                raise ExporterError(f"CloudWatch {op_name} failed ({code}): {msg}") from exc
            except BotoCoreError as exc:
                raise ExporterError(f"CloudWatch {op_name} transport error: {exc}") from exc

        return retry_call(
            _call,
            is_retryable=lambda exc: isinstance(exc, ThrottlingError),
            policy=self._retry_policy,
        )

    def _publish_metrics(self, metric_records: Sequence[MetricRecord]) -> int:
        if not metric_records:
            return 0
        seen_schemas: set[str] = set()
        metric_data: list[dict[str, Any]] = []
        for rec in metric_records:
            cw_dims = self._sanitize_dimensions(rec.dimensions, seen_schemas)
            metric_data.append(
                {
                    "MetricName": rec.metric_name,
                    "Dimensions": cw_dims,
                    "Timestamp": rec.timestamp.astimezone(UTC),
                    "Value": float(rec.metric_value),
                    "Unit": _UNIT_MAP.get(rec.unit, "None"),
                }
            )

        published = 0
        batch_size = 20
        for idx in range(0, len(metric_data), batch_size):
            batch = metric_data[idx : idx + batch_size]
            self._invoke_retryable(
                "put_metric_data",
                lambda b=batch: self._cw.put_metric_data(
                    Namespace=self._config.namespace,
                    MetricData=b,
                ),
            )
            published += len(batch)
        return published

    def _publish_detail_logs(
        self,
        detail_records: Sequence[MetricRecord],
        violations: Sequence[ThresholdViolation],
        correlation_id: str,
    ) -> int:
        if not self._config.publish_detail_logs:
            return 0
        if not detail_records and not violations:
            return 0

        log_group = self._config.log_group_name
        stream_name = f"redwatch/{datetime.now(UTC):%Y/%m/%d}/{correlation_id}"

        creators: tuple[Callable[[], Any], ...] = (
            lambda: self._logs.create_log_group(logGroupName=log_group),
            lambda: self._logs.create_log_stream(logGroupName=log_group, logStreamName=stream_name),
        )
        for creator in creators:
            try:
                creator()
            except ClientError as exc:
                code = str(exc.response.get("Error", {}).get("Code", ""))
                if code != "ResourceAlreadyExistsException":
                    logger.warning(
                        "CloudWatch Logs setup warning",
                        extra={"error_code": code, "log_group": log_group},
                    )

        events: list[dict[str, Any]] = []
        for rec in detail_records:
            payload = {
                "event_type": "detail_record",
                "correlation_id": correlation_id,
                **rec.to_contract_dict(),
            }
            events.append(
                {
                    "timestamp": int(rec.timestamp.timestamp() * 1000),
                    "message": redact_secrets(json.dumps(payload, default=str)),
                }
            )
        for violation in violations:
            payload = {
                "event_type": "threshold_violation",
                "correlation_id": correlation_id,
                **violation.model_dump(mode="json"),
            }
            events.append(
                {
                    "timestamp": int(violation.timestamp.timestamp() * 1000),
                    "message": redact_secrets(json.dumps(payload, default=str)),
                }
            )

        events.sort(key=lambda e: e["timestamp"])
        sent = 0
        for idx in range(0, len(events), 100):
            batch = events[idx : idx + 100]
            self._invoke_retryable(
                "put_log_events",
                lambda b=batch: self._logs.put_log_events(
                    logGroupName=log_group,
                    logStreamName=stream_name,
                    logEvents=b,
                ),
            )
            sent += len(batch)
        return sent

    def export(
        self,
        records: Sequence[MetricRecord],
        *,
        violations: Sequence[ThresholdViolation] = (),
        metadata: dict[str, Any] | None = None,
    ) -> ExportResult:
        corr_id = str((metadata or {}).get("correlation_id") or get_correlation_id())
        metric_records = [r for r in records if r.record_type == RecordType.METRIC]
        detail_records = [r for r in records if r.record_type == RecordType.DETAIL]

        published_metrics = self._publish_metrics(metric_records)
        published_logs = self._publish_detail_logs(detail_records, violations, corr_id)
        return ExportResult(
            exporter=self.name,
            success=True,
            exported_count=published_metrics + published_logs,
            details={
                "metrics_published": published_metrics,
                "log_events_published": published_logs,
                "namespace": self._config.namespace,
            },
        )

    def health_check(self) -> HealthCheckResult:
        try:
            self._cw.list_metrics(Namespace=self._config.namespace)
            return HealthCheckResult(
                component=f"exporter:{self.name}",
                healthy=True,
                message=f"CloudWatch namespace '{self._config.namespace}' reachable",
            )
        except Exception as exc:  # noqa: BLE001
            return HealthCheckResult(
                component=f"exporter:{self.name}",
                healthy=False,
                message=str(exc),
            )
