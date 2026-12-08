"""Unit tests for the ProcessingEngine and normalizer/aggregator functions."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from redwatch.config import AlertsConfig
from redwatch.core.models import MetricRecord, MetricUnit, RecordType
from redwatch.processing import (
    ProcessingEngine,
    convert_unit,
    normalize_records,
    percentile,
)


def test_convert_unit_bytes_and_time() -> None:
    assert convert_unit(1024.0, MetricUnit.MEGABYTES, MetricUnit.GIGABYTES) == pytest.approx(1.0)
    assert convert_unit(2500.0, MetricUnit.MILLISECONDS, MetricUnit.SECONDS) == pytest.approx(2.5)
    with pytest.raises(ValueError, match="Incompatible"):
        convert_unit(1.0, MetricUnit.BYTES, MetricUnit.SECONDS)


def test_normalize_filters_nan_and_deduplicates() -> None:
    ts = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    rec = MetricRecord(
        cluster_id="c1",
        database="dev",
        collector="storage",
        metric_name="total_storage_gb",
        metric_value=10.5,
        unit=MetricUnit.GIGABYTES,
        timestamp=ts,
    )
    nan_rec = rec.model_copy(update={"metric_value": float("nan")})
    out = normalize_records([rec, rec, nan_rec])
    assert len(out) == 1
    assert out[0].metric_value == 10.5


def test_percentile_calculations() -> None:
    assert percentile([10, 20, 30, 40, 50], 50) == pytest.approx(30.0)
    assert percentile([10, 20, 30, 40], 95) == pytest.approx(38.5)


def test_processing_engine_aggregates_growth_and_violations() -> None:
    ts = datetime(2026, 12, 8, 12, 0, tzinfo=UTC)
    records = [
        MetricRecord(
            cluster_id="c1",
            database="dev",
            collector="storage",
            metric_name="total_storage_gb",
            metric_value=130.0,
            unit=MetricUnit.GIGABYTES,
            timestamp=ts,
            record_type=RecordType.METRIC,
        ),
        MetricRecord(
            cluster_id="c1",
            database="dev",
            collector="cluster_health",
            metric_name="cpu_utilization_pct",
            metric_value=92.0,
            unit=MetricUnit.PERCENT,
            timestamp=ts,
            record_type=RecordType.METRIC,
        ),
        MetricRecord(
            cluster_id="c1",
            database="dev",
            collector="query_performance",
            metric_name="query_duration_seconds",
            metric_value=420.0,
            unit=MetricUnit.SECONDS,
            timestamp=ts,
            metadata={"query_id": "q1"},
            record_type=RecordType.DETAIL,
        ),
        MetricRecord(
            cluster_id="c1",
            database="dev",
            collector="query_performance",
            metric_name="query_duration_seconds",
            metric_value=20.0,
            unit=MetricUnit.SECONDS,
            timestamp=ts,
            metadata={"query_id": "q2"},
            record_type=RecordType.DETAIL,
        ),
    ]
    engine = ProcessingEngine(
        AlertsConfig(
            cpu_threshold=80.0,
            query_duration_seconds=300.0,
            storage_growth_pct_threshold=20.0,
        )
    )
    batch = engine.process(records, previous_total_storage_gb=100.0)
    names = {r.metric_name for r in batch.records}
    assert "storage_growth_pct" in names
    assert "query_duration_seconds_p95" in names
    assert "query_duration_seconds_avg" in names
    violation_metrics = {v.metric_name for v in batch.violations}
    assert "cpu_utilization_pct" in violation_metrics
    assert "storage_growth_pct" in violation_metrics
    assert "query_duration_seconds" in violation_metrics
