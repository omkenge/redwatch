"""Unit tests for CloudWatch, S3 Parquet, and Prometheus exporters."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any

import pyarrow.parquet as pq
from botocore.exceptions import ClientError

from redwatch.config.schema import (
    CloudWatchExporterConfig,
    PrometheusExporterConfig,
    S3ExporterConfig,
)
from redwatch.core.models import (
    MetricRecord,
    MetricUnit,
    RecordType,
    ThresholdViolation,
)
from redwatch.exporters import (
    CloudWatchExporter,
    PrometheusExporter,
    S3Exporter,
    create_default_exporter_registry,
)


class _FakeCWClient:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def put_metric_data(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        return {}

    def list_metrics(self, **kwargs: Any) -> dict[str, Any]:
        return {"Metrics": []}


class _FakeLogsClient:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def create_log_group(self, **kwargs: Any) -> dict[str, Any]:
        raise ClientError(
            {"Error": {"Code": "ResourceAlreadyExistsException", "Message": "exists"}},
            "CreateLogGroup",
        )

    def create_log_stream(self, **kwargs: Any) -> dict[str, Any]:
        return {}

    def put_log_events(self, **kwargs: Any) -> dict[str, Any]:
        self.events.extend(kwargs["logEvents"])
        return {}


class _FakeS3Client:
    def __init__(self) -> None:
        self.objects: list[dict[str, Any]] = []

    def put_object(self, **kwargs: Any) -> dict[str, Any]:
        self.objects.append(kwargs)
        return {"ETag": '"etag-1"'}

    def head_bucket(self, **kwargs: Any) -> dict[str, Any]:
        return {}


def _sample_records() -> list[MetricRecord]:
    ts = datetime(2026, 12, 8, 15, 30, tzinfo=UTC)
    return [
        MetricRecord(
            account_id="123456789012",
            region="ap-south-1",
            cluster_id="prod-rs",
            database="dev",
            collector="storage",
            metric_name="schema_storage_gb",
            metric_value=120.5,
            unit=MetricUnit.GIGABYTES,
            timestamp=ts,
            dimensions={
                "ClusterId": "prod-rs",
                "Environment": "production",
                "Database": "dev",
                "Collector": "storage",
                "Schema": "sales",
                "QueryId": "should-be-stripped",
            },
            record_type=RecordType.METRIC,
        ),
        MetricRecord(
            account_id="123456789012",
            region="ap-south-1",
            cluster_id="prod-rs",
            database="dev",
            collector="query_performance",
            metric_name="query_duration_seconds",
            metric_value=310.0,
            unit=MetricUnit.SECONDS,
            timestamp=ts,
            dimensions={"ClusterId": "prod-rs"},
            metadata={"query_id": "q-101", "query_text": "SELECT 1"},
            record_type=RecordType.DETAIL,
        ),
    ]


def test_default_exporter_registry() -> None:
    reg = create_default_exporter_registry()
    assert reg.list_names() == ["cloudwatch", "prometheus", "s3"]


def test_cloudwatch_exporter_bounds_dimensions_and_splits_logs() -> None:
    cw = _FakeCWClient()
    logs = _FakeLogsClient()
    exp = CloudWatchExporter(
        config=CloudWatchExporterConfig(namespace="RedWatch/Redshift", max_schema_dimensions=1),
        region="ap-south-1",
        cw_client=cw,
        logs_client=logs,
    )
    records = _sample_records()
    violation = ThresholdViolation(
        metric_name="query_duration_seconds",
        collector="query_performance",
        cluster_id="prod-rs",
        actual_value=310.0,
        threshold_value=300.0,
        unit=MetricUnit.SECONDS,
        message="Slow query",
    )
    res = exp.export(records, violations=[violation], metadata={"correlation_id": "corr-1"})
    assert res.success is True
    assert res.details["metrics_published"] == 1
    assert res.details["log_events_published"] == 2
    sent_dims = {d["Name"] for d in cw.calls[0]["MetricData"][0]["Dimensions"]}
    assert "QueryId" not in sent_dims
    assert "Schema" in sent_dims
    assert exp.health_check().healthy is True


def test_s3_exporter_writes_valid_partitioned_parquet() -> None:
    s3 = _FakeS3Client()
    exp = S3Exporter(
        config=S3ExporterConfig(enabled=True, bucket="redwatch-hist"),
        region="ap-south-1",
        account_id="123456789012",
        s3_client=s3,
    )
    res = exp.export(_sample_records(), metadata={"correlation_id": "abc123"})
    assert res.success is True
    assert res.exported_count == 2
    assert len(s3.objects) == 2

    first_obj = s3.objects[0]
    assert first_obj["ServerSideEncryption"] == "AES256"
    assert first_obj["Key"].startswith("123456789012/ap-south-1/prod-rs/2026/12/08/")
    table = pq.read_table(io.BytesIO(first_obj["Body"]))
    assert table.num_rows == 1
    assert exp.health_check().healthy is True


def test_prometheus_exporter_exposition() -> None:
    exp = PrometheusExporter(config=PrometheusExporterConfig(enabled=True, port=9108))
    res = exp.export(_sample_records())
    assert res.success is True
    assert res.exported_count == 1  # only METRIC records
    text = exp.format_metrics()
    assert "redwatch_redshift_schema_storage_gb" in text
    assert 'cluster_id="prod-rs"' in text
    assert exp.health_check().healthy is True
