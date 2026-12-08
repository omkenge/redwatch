"""Processing pipeline orchestrating normalization, aggregation, growth, and alerts."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from redwatch.config.schema import AlertsConfig
from redwatch.core.models import MetricRecord, MetricUnit, RecordType, ThresholdViolation
from redwatch.processing.aggregator import aggregate_detail_metrics, evaluate_thresholds
from redwatch.processing.normalizer import (
    compute_storage_growth_rate_pct,
    normalize_records,
)


@dataclass(frozen=True)
class ProcessedBatch:
    """Output of ProcessingEngine ready for exporters."""

    records: list[MetricRecord]
    violations: list[ThresholdViolation] = field(default_factory=list)


class ProcessingEngine:
    """Stateless metric processing engine decoupled from AWS exporters."""

    def __init__(self, alerts_config: AlertsConfig | None = None) -> None:
        self._alerts_config = alerts_config or AlertsConfig()

    def process(
        self,
        raw_records: Sequence[MetricRecord],
        *,
        previous_total_storage_gb: float | None = None,
    ) -> ProcessedBatch:
        """Normalize records, derive aggregates & growth metrics, and check thresholds."""
        normalized = normalize_records(raw_records)
        aggregates = aggregate_detail_metrics(normalized)

        derived: list[MetricRecord] = []
        if previous_total_storage_gb is not None:
            for rec in normalized:
                if (
                    rec.collector == "storage"
                    and rec.metric_name == "total_storage_gb"
                    and rec.record_type == RecordType.METRIC
                ):
                    growth_pct = compute_storage_growth_rate_pct(
                        rec.metric_value, previous_total_storage_gb
                    )
                    if growth_pct is not None:
                        derived.append(
                            rec.model_copy(
                                update={
                                    "metric_name": "storage_growth_pct",
                                    "metric_value": round(growth_pct, 4),
                                    "unit": MetricUnit.PERCENT,
                                    "metadata": {
                                        **rec.metadata,
                                        "previous_total_storage_gb": previous_total_storage_gb,
                                    },
                                }
                            )
                        )
                    break

        combined = normalize_records([*normalized, *aggregates, *derived])
        violations = evaluate_thresholds(combined, self._alerts_config)
        return ProcessedBatch(records=combined, violations=violations)
