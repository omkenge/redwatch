"""QueryPerformanceCollector: collects top-N slowest Redshift queries and timings."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from redwatch.collectors.base import SqlCollectorBase
from redwatch.core.interfaces import CollectorContext
from redwatch.core.models import MetricRecord, MetricUnit, RecordType
from redwatch.utils.redaction import redact_query_text


class QueryPerformanceCollector(SqlCollectorBase):
    """Collects slowest queries, execution/queue durations, and returned rows/bytes."""

    name = "query_performance"
    version = "1.0.0"
    required_permissions = (
        "redshift-data:ExecuteStatement",
        "redshift-data:DescribeStatement",
        "redshift-data:GetStatementResult",
        "SQL: SELECT ON sys_query_history",
    )

    def collect(self, context: CollectorContext) -> list[dict[str, Any]]:
        top_n = int(context.settings.get("top_n", 30))
        lookback = int(context.settings.get("lookback_minutes", 60))
        return self._run_capability_sql(
            context,
            params={"top_n": top_n, "lookback_minutes": lookback},
        )

    def transform(
        self,
        raw_data: list[dict[str, Any]],
        context: CollectorContext,
    ) -> list[MetricRecord]:
        now = datetime.now(UTC)
        redact_literals = bool(context.settings.get("redact_literals", True))
        records: list[MetricRecord] = []

        for row in raw_data:
            query_id = str(row.get("query_id") or "")
            exec_sec = float(row.get("execution_seconds") or 0.0)
            queue_sec = float(row.get("queue_seconds") or 0.0)
            elapsed_sec = float(row.get("elapsed_seconds") or exec_sec)
            returned_rows = int(row.get("returned_rows") or 0)
            returned_bytes = int(row.get("returned_bytes") or 0)
            redacted_sql = redact_query_text(
                str(row.get("query_text") or ""),
                redact_literals=redact_literals,
            )

            meta = {
                "query_id": query_id,
                "database_name": str(row.get("database_name") or context.database),
                "user_id": row.get("user_id"),
                "query_type": str(row.get("query_type") or "UNKNOWN"),
                "status": str(row.get("status") or "unknown"),
                "start_time": str(row.get("start_time") or ""),
                "end_time": str(row.get("end_time") or ""),
                "queue_seconds": queue_sec,
                "elapsed_seconds": elapsed_sec,
                "returned_rows": returned_rows,
                "returned_bytes": returned_bytes,
                "query_text": redacted_sql,
            }

            records.append(
                self.make_record(
                    context,
                    metric_name="query_duration_seconds",
                    metric_value=round(exec_sec, 4),
                    unit=MetricUnit.SECONDS,
                    timestamp=now,
                    metadata=meta,
                    record_type=RecordType.DETAIL,
                )
            )
            records.append(
                self.make_record(
                    context,
                    metric_name="query_queue_seconds",
                    metric_value=round(queue_sec, 4),
                    unit=MetricUnit.SECONDS,
                    timestamp=now,
                    metadata={"query_id": query_id, "query_type": meta["query_type"]},
                    record_type=RecordType.DETAIL,
                )
            )
            records.append(
                self.make_record(
                    context,
                    metric_name="query_returned_bytes",
                    metric_value=float(returned_bytes),
                    unit=MetricUnit.BYTES,
                    timestamp=now,
                    metadata={"query_id": query_id, "returned_rows": returned_rows},
                    record_type=RecordType.DETAIL,
                )
            )

        records.append(
            self.make_record(
                context,
                metric_name="slow_queries_analyzed",
                metric_value=float(len(raw_data)),
                unit=MetricUnit.COUNT,
                timestamp=now,
                record_type=RecordType.METRIC,
            )
        )
        return records
