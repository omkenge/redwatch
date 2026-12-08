"""Amazon S3 Parquet exporter for historical RedWatch observability records."""

from __future__ import annotations

import io
import json
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from redwatch.config.schema import S3ExporterConfig
from redwatch.core.interfaces import BaseExporter
from redwatch.core.models import (
    ExportResult,
    HealthCheckResult,
    MetricRecord,
    ThresholdViolation,
)
from redwatch.utils.errors import ExporterError, ThrottlingError
from redwatch.utils.logging import get_correlation_id
from redwatch.utils.redaction import redact_data, redact_secrets
from redwatch.utils.retry import RetryPolicy, retry_call


def _import_pyarrow() -> tuple[Any, Any]:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise ExporterError(
            "pyarrow is required for S3 Parquet export. Install with: pip install 'redwatch[s3]'"
        ) from exc
    return pa, pq


def records_to_parquet_bytes(records: Sequence[MetricRecord]) -> bytes:
    """Serialize MetricRecord sequence into compressed Parquet bytes."""
    pa, pq = _import_pyarrow()
    rows = []
    for rec in records:
        rows.append(
            {
                "schema_version": rec.schema_version,
                "platform": rec.platform,
                "deployment_type": rec.deployment_type.value,
                "account_id": rec.account_id or "unknown",
                "region": rec.region,
                "cluster_id": rec.cluster_id,
                "database": rec.database,
                "collector": rec.collector,
                "record_type": rec.record_type.value,
                "metric_name": rec.metric_name,
                "metric_value": float(rec.metric_value),
                "unit": rec.unit.value,
                "timestamp": rec.timestamp.astimezone(UTC).isoformat(),
                "dimensions_json": redact_secrets(
                    json.dumps(redact_data(rec.dimensions), sort_keys=True)
                ),
                "metadata_json": redact_secrets(
                    json.dumps(redact_data(rec.metadata), sort_keys=True, default=str)
                ),
            }
        )
    table = pa.Table.from_pylist(rows)
    buf = io.BytesIO()
    pq.write_table(table, buf, compression="snappy")
    return buf.getvalue()


class S3Exporter(BaseExporter):
    """Exports normalized monitoring records to S3 as partitioned Parquet files."""

    name = "s3"

    def __init__(
        self,
        *,
        config: S3ExporterConfig,
        region: str,
        account_id: str | None = None,
        s3_client: Any | None = None,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        if not config.bucket:
            raise ExporterError("S3Exporter requires exporters.s3.bucket to be configured")
        self._config = config
        self._region = region
        self._account_id = account_id or "unknown"
        self._s3 = s3_client or boto3.client("s3", region_name=region)
        self._retry_policy = retry_policy or RetryPolicy()

    @staticmethod
    def _sanitize_key_segment(segment: str, *, field_name: str) -> str:
        cleaned = segment.strip().strip("/")
        if not cleaned or ".." in cleaned or "/" in cleaned or "\\" in cleaned:
            raise ExporterError(f"Unsafe S3 key segment for '{field_name}': {segment!r}")
        return cleaned

    def build_object_key(
        self,
        *,
        account_id: str,
        region: str,
        cluster_id: str,
        timestamp: datetime,
        collector: str,
        correlation_id: str,
    ) -> str:
        """Build S3 object key matching account_id/region/cluster_id/year/month/day/collector/."""
        ts = timestamp.astimezone(UTC)
        parts: list[str] = []
        prefix = self._config.prefix.strip("/")
        if prefix:
            if ".." in prefix.split("/") or "\\" in prefix:
                raise ExporterError(f"Unsafe S3 prefix: {self._config.prefix!r}")
            parts.append(prefix)
        safe_corr = self._sanitize_key_segment(correlation_id, field_name="correlation_id")
        parts.extend(
            [
                self._sanitize_key_segment(account_id, field_name="account_id"),
                self._sanitize_key_segment(region, field_name="region"),
                self._sanitize_key_segment(cluster_id, field_name="cluster_id"),
                f"{ts:%Y}",
                f"{ts:%m}",
                f"{ts:%d}",
                self._sanitize_key_segment(collector, field_name="collector"),
                f"data_{ts:%H%M%S}_{safe_corr}.parquet",
            ]
        )
        return "/".join(parts)

    def _put_parquet(self, key: str, payload: bytes) -> None:
        put_kwargs: dict[str, Any] = {
            "Bucket": self._config.bucket,
            "Key": key,
            "Body": payload,
            "ContentType": "application/octet-stream",
        }
        if self._config.kms_key_id:
            put_kwargs["ServerSideEncryption"] = "aws:kms"
            put_kwargs["SSEKMSKeyId"] = self._config.kms_key_id
        else:
            put_kwargs["ServerSideEncryption"] = "AES256"

        def _invoke() -> Any:
            try:
                return self._s3.put_object(**put_kwargs)
            except ClientError as exc:
                code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
                msg = str(exc.response.get("Error", {}).get("Message", str(exc)))
                if code in {"SlowDown", "Throttling", "ServiceUnavailable"}:
                    raise ThrottlingError(f"S3 put_object throttled: {msg}") from exc
                raise ExporterError(f"S3 put_object failed ({code}): {msg}") from exc
            except BotoCoreError as exc:
                raise ExporterError(f"S3 transport error: {exc}") from exc

        retry_call(
            _invoke,
            is_retryable=lambda exc: isinstance(exc, ThrottlingError),
            policy=self._retry_policy,
        )

    def export(
        self,
        records: Sequence[MetricRecord],
        *,
        violations: Sequence[ThresholdViolation] = (),
        metadata: dict[str, Any] | None = None,
    ) -> ExportResult:
        if not records:
            return ExportResult(
                exporter=self.name,
                success=True,
                exported_count=0,
                details={"files_written": 0},
            )

        corr_id = str((metadata or {}).get("correlation_id") or get_correlation_id())
        grouped: dict[tuple[str, str, str, str, str, str], list[MetricRecord]] = defaultdict(list)
        for rec in records:
            ts = rec.timestamp.astimezone(UTC)
            acct = rec.account_id or self._account_id
            key_tuple = (
                acct,
                rec.region or self._region,
                rec.cluster_id,
                f"{ts:%Y}",
                f"{ts:%m}",
                f"{ts:%d}/{rec.collector}",
            )
            grouped[key_tuple].append(rec)

        uploaded_keys: list[str] = []
        total_written = 0
        for (_, region, cluster_id, _, _, _), group_records in grouped.items():
            sample = group_records[0]
            obj_key = self.build_object_key(
                account_id=sample.account_id or self._account_id,
                region=region,
                cluster_id=cluster_id,
                timestamp=sample.timestamp,
                collector=sample.collector,
                correlation_id=corr_id,
            )
            parquet_bytes = records_to_parquet_bytes(group_records)
            self._put_parquet(obj_key, parquet_bytes)
            uploaded_keys.append(obj_key)
            total_written += len(group_records)

        return ExportResult(
            exporter=self.name,
            success=True,
            exported_count=total_written,
            details={
                "bucket": self._config.bucket,
                "files_written": len(uploaded_keys),
                "keys": uploaded_keys,
            },
        )

    def health_check(self) -> HealthCheckResult:
        try:
            self._s3.head_bucket(Bucket=self._config.bucket)
            return HealthCheckResult(
                component=f"exporter:{self.name}",
                healthy=True,
                message=f"S3 bucket '{self._config.bucket}' accessible",
            )
        except Exception as exc:  # noqa: BLE001
            return HealthCheckResult(
                component=f"exporter:{self.name}",
                healthy=False,
                message=str(exc),
            )
