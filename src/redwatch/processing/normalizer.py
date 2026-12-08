"""Record normalization, unit conversion, timestamp validation, and deduplication."""

from __future__ import annotations

import math
from collections.abc import Iterable
from datetime import UTC, datetime

from redwatch.core.models import MetricRecord, MetricUnit

_BYTE_FACTORS: dict[MetricUnit, float] = {
    MetricUnit.BYTES: 1.0,
    MetricUnit.MEGABYTES: 1024.0**2,
    MetricUnit.GIGABYTES: 1024.0**3,
}

_TIME_FACTORS: dict[MetricUnit, float] = {
    MetricUnit.MILLISECONDS: 0.001,
    MetricUnit.SECONDS: 1.0,
}


def convert_unit(value: float, from_unit: MetricUnit, to_unit: MetricUnit) -> float:
    """Convert numeric metric values between compatible byte or time units."""
    if from_unit == to_unit:
        return value
    if from_unit in _BYTE_FACTORS and to_unit in _BYTE_FACTORS:
        in_bytes = value * _BYTE_FACTORS[from_unit]
        return in_bytes / _BYTE_FACTORS[to_unit]
    if from_unit in _TIME_FACTORS and to_unit in _TIME_FACTORS:
        in_seconds = value * _TIME_FACTORS[from_unit]
        return in_seconds / _TIME_FACTORS[to_unit]
    raise ValueError(f"Incompatible unit conversion: {from_unit.value} -> {to_unit.value}")


def normalize_records(records: Iterable[MetricRecord]) -> list[MetricRecord]:
    """Filter NaN/Inf values, normalize timestamps to UTC, and deduplicate records."""
    seen: set[tuple[str, str, str, str, str, tuple[tuple[str, str], ...]]] = set()
    normalized: list[MetricRecord] = []

    for rec in records:
        if math.isnan(rec.metric_value) or math.isinf(rec.metric_value):
            continue

        ts = rec.timestamp
        ts = ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts.astimezone(UTC)

        # Normalize dimensions tuple for deterministic deduplication
        dim_key = tuple(sorted(rec.dimensions.items()))
        # For detail records include unique query/table identifiers if present
        detail_id = str(
            rec.metadata.get("query_id")
            or rec.metadata.get("table_id")
            or rec.metadata.get("table")
            or ""
        )
        dedup_key = (
            rec.cluster_id,
            rec.database,
            rec.collector,
            rec.metric_name,
            f"{ts.isoformat()}:{detail_id}",
            dim_key,
        )
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        if ts != rec.timestamp:
            rec = rec.model_copy(update={"timestamp": ts})
        normalized.append(rec)

    return normalized


def compute_storage_growth_rate_pct(
    current_gb: float,
    previous_gb: float | None,
) -> float | None:
    """Compute percentage storage growth relative to a previous snapshot."""
    if previous_gb is None or previous_gb <= 0:
        return None
    return ((current_gb - previous_gb) / previous_gb) * 100.0


def parse_utc_now() -> datetime:
    """Return current UTC timestamp."""
    return datetime.now(UTC)
