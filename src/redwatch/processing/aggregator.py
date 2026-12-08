"""Metric aggregation, percentile calculation, and threshold violation checks."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence

from redwatch.config.schema import AlertsConfig
from redwatch.core.models import (
    MetricRecord,
    MetricUnit,
    RecordType,
    ThresholdViolation,
)


def percentile(values: Sequence[float], pct: float) -> float:
    """Compute linear-interpolated percentile (0..100) for a non-empty sequence."""
    if not values:
        raise ValueError("Cannot compute percentile of empty sequence")
    if not 0.0 <= pct <= 100.0:
        raise ValueError("Percentile must be between 0 and 100")
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (pct / 100.0) * (len(ordered) - 1)
    lower = math.floor(rank)
    upper = math.ceil(rank)
    if lower == upper:
        return float(ordered[lower])
    fraction = rank - lower
    return float(ordered[lower] + (ordered[upper] - ordered[lower]) * fraction)


def aggregate_detail_metrics(records: Sequence[MetricRecord]) -> list[MetricRecord]:
    """Summarize detail records (e.g. per-query duration/spill) into low-cardinality metrics."""
    grouped: dict[tuple[str, str, str, str, MetricUnit], list[MetricRecord]] = defaultdict(list)
    for rec in records:
        if rec.record_type != RecordType.DETAIL:
            continue
        key = (rec.cluster_id, rec.database, rec.collector, rec.metric_name, rec.unit)
        grouped[key].append(rec)

    aggregated: list[MetricRecord] = []
    for (cluster_id, database, collector, metric_name, unit), items in grouped.items():
        values = [item.metric_value for item in items]
        sample = items[0]
        env_dim = (
            {"Environment": sample.dimensions["Environment"]}
            if "Environment" in sample.dimensions
            else {}
        )
        agg_ts = max(item.timestamp for item in items)
        agg_dims = {
            "ClusterId": cluster_id,
            "Database": database,
            "Collector": collector,
            **env_dim,
        }

        stats: list[tuple[str, float, MetricUnit]] = [
            (f"{metric_name}_avg", sum(values) / len(values), unit),
            (f"{metric_name}_p50", percentile(values, 50.0), unit),
            (f"{metric_name}_p95", percentile(values, 95.0), unit),
            (f"{metric_name}_max", max(values), unit),
            (f"{metric_name}_sum", sum(values), unit),
            (f"{metric_name}_sample_count", float(len(values)), MetricUnit.COUNT),
        ]
        for agg_name, agg_val, agg_unit in stats:
            aggregated.append(
                MetricRecord(
                    platform=sample.platform,
                    deployment_type=sample.deployment_type,
                    account_id=sample.account_id,
                    region=sample.region,
                    cluster_id=cluster_id,
                    database=database,
                    collector=collector,
                    metric_name=agg_name,
                    metric_value=round(agg_val, 4),
                    unit=agg_unit,
                    timestamp=agg_ts,
                    dimensions=agg_dims,
                    record_type=RecordType.METRIC,
                )
            )
    return aggregated


def evaluate_thresholds(
    records: Sequence[MetricRecord],
    alerts: AlertsConfig,
) -> list[ThresholdViolation]:
    """Identify threshold violations across normalized metric records."""
    if not alerts.enabled:
        return []

    violations: list[ThresholdViolation] = []
    for rec in records:
        value = rec.metric_value
        name = rec.metric_name

        if name == "cpu_utilization_pct" and value > alerts.cpu_threshold:
            violations.append(
                ThresholdViolation(
                    metric_name=name,
                    collector=rec.collector,
                    cluster_id=rec.cluster_id,
                    actual_value=value,
                    threshold_value=alerts.cpu_threshold,
                    unit=rec.unit,
                    severity="CRITICAL" if value >= 95.0 else "WARNING",
                    message=(
                        f"CPU utilization {value:.1f}% exceeded threshold "
                        f"{alerts.cpu_threshold:.1f}%"
                    ),
                    timestamp=rec.timestamp,
                )
            )
        elif name == "storage_utilization_pct" and value > alerts.storage_threshold:
            violations.append(
                ThresholdViolation(
                    metric_name=name,
                    collector=rec.collector,
                    cluster_id=rec.cluster_id,
                    actual_value=value,
                    threshold_value=alerts.storage_threshold,
                    unit=rec.unit,
                    severity="CRITICAL" if value >= 95.0 else "WARNING",
                    message=(
                        f"Storage utilization {value:.1f}% exceeded threshold "
                        f"{alerts.storage_threshold:.1f}%"
                    ),
                    timestamp=rec.timestamp,
                )
            )
        elif name in {"query_duration_seconds", "query_duration_seconds_max"} and (
            value > alerts.query_duration_seconds
        ):
            violations.append(
                ThresholdViolation(
                    metric_name=name,
                    collector=rec.collector,
                    cluster_id=rec.cluster_id,
                    actual_value=value,
                    threshold_value=alerts.query_duration_seconds,
                    unit=rec.unit,
                    severity="WARNING",
                    message=(
                        f"Query duration {value:.1f}s exceeded threshold "
                        f"{alerts.query_duration_seconds:.1f}s"
                    ),
                    timestamp=rec.timestamp,
                )
            )
        elif name == "failed_queries_count" and value >= alerts.failed_queries_threshold:
            violations.append(
                ThresholdViolation(
                    metric_name=name,
                    collector=rec.collector,
                    cluster_id=rec.cluster_id,
                    actual_value=value,
                    threshold_value=float(alerts.failed_queries_threshold),
                    unit=rec.unit,
                    severity="WARNING",
                    message=(
                        f"Failed queries count {int(value)} reached threshold "
                        f"{alerts.failed_queries_threshold}"
                    ),
                    timestamp=rec.timestamp,
                )
            )
        elif name in {"query_disk_spill_mb", "query_disk_spill_mb_sum"} and (
            value > alerts.disk_spill_mb_threshold
        ):
            violations.append(
                ThresholdViolation(
                    metric_name=name,
                    collector=rec.collector,
                    cluster_id=rec.cluster_id,
                    actual_value=value,
                    threshold_value=alerts.disk_spill_mb_threshold,
                    unit=rec.unit,
                    severity="WARNING",
                    message=(
                        f"Disk spill {value:.1f} MB exceeded threshold "
                        f"{alerts.disk_spill_mb_threshold:.1f} MB"
                    ),
                    timestamp=rec.timestamp,
                )
            )
        elif name == "storage_growth_pct" and value > alerts.storage_growth_pct_threshold:
            violations.append(
                ThresholdViolation(
                    metric_name=name,
                    collector=rec.collector,
                    cluster_id=rec.cluster_id,
                    actual_value=value,
                    threshold_value=alerts.storage_growth_pct_threshold,
                    unit=rec.unit,
                    severity="WARNING",
                    message=(
                        f"Storage growth {value:.2f}% exceeded threshold "
                        f"{alerts.storage_growth_pct_threshold:.2f}%"
                    ),
                    timestamp=rec.timestamp,
                )
            )

    return violations
