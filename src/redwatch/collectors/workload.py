"""WorkloadCollector: collects query concurrency, throughput, queueing, and failures."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from redwatch.collectors.base import SqlCollectorBase
from redwatch.core.interfaces import CollectorContext
from redwatch.core.models import MetricRecord, MetricUnit, RecordType


class WorkloadCollector(SqlCollectorBase):
    """Collects active, queued, completed, failed, cancelled queries and throughput."""

    name = "workload"
    version = "1.0.0"
    required_permissions = (
        "redshift-data:ExecuteStatement",
        "redshift-data:DescribeStatement",
        "redshift-data:GetStatementResult",
        "SQL: SELECT ON sys_query_history",
    )

    def collect(self, context: CollectorContext) -> list[dict[str, Any]]:
        lookback = int(context.settings.get("lookback_minutes", 15))
        return self._run_capability_sql(context, params={"lookback_minutes": lookback})

    def transform(
        self,
        raw_data: list[dict[str, Any]],
        context: CollectorContext,
    ) -> list[MetricRecord]:
        now = datetime.now(UTC)
        lookback = max(1, int(context.settings.get("lookback_minutes", 15)))
        row = raw_data[0] if raw_data else {}

        active = float(row.get("active_queries") or 0)
        queued = float(row.get("queued_queries") or 0)
        completed = float(row.get("completed_queries") or 0)
        failed = float(row.get("failed_queries") or 0)
        cancelled = float(row.get("cancelled_queries") or 0)
        total = float(row.get("total_queries") or 0)
        avg_queue = float(row.get("avg_queue_seconds") or 0.0)

        throughput_per_min = round(total / float(lookback), 4)
        failure_rate_pct = round((failed / total) * 100.0, 4) if total > 0 else 0.0

        metrics: list[tuple[str, float, MetricUnit]] = [
            ("active_queries_count", active, MetricUnit.COUNT),
            ("queued_queries_count", queued, MetricUnit.COUNT),
            ("completed_queries_count", completed, MetricUnit.COUNT),
            ("failed_queries_count", failed, MetricUnit.COUNT),
            ("cancelled_queries_count", cancelled, MetricUnit.COUNT),
            ("total_queries_count", total, MetricUnit.COUNT),
            ("query_throughput_per_min", throughput_per_min, MetricUnit.COUNT),
            ("query_failure_rate_pct", failure_rate_pct, MetricUnit.PERCENT),
            ("avg_queue_seconds", round(avg_queue, 4), MetricUnit.SECONDS),
        ]

        return [
            self.make_record(
                context,
                metric_name=name,
                metric_value=val,
                unit=unit,
                timestamp=now,
                record_type=RecordType.METRIC,
            )
            for name, val, unit in metrics
        ]
