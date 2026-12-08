"""TableHealthCollector: collects unsorted %, stats freshness, skew, and vacuum needs."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from redwatch.collectors.base import SqlCollectorBase
from redwatch.core.interfaces import CollectorContext
from redwatch.core.models import MetricRecord, MetricUnit, RecordType


class TableHealthCollector(SqlCollectorBase):
    """Collects table unsorted percentage, stats_off, skew, and vacuum indicators."""

    name = "table_health"
    version = "1.0.0"
    required_permissions = (
        "redshift-data:ExecuteStatement",
        "redshift-data:DescribeStatement",
        "redshift-data:GetStatementResult",
        "SQL: SELECT ON svv_table_info",
    )

    def collect(self, context: CollectorContext) -> list[dict[str, Any]]:
        limit = int(context.settings.get("top_n_tables", 25))
        return self._run_capability_sql(context, params={"limit": limit})

    def transform(
        self,
        raw_data: list[dict[str, Any]],
        context: CollectorContext,
    ) -> list[MetricRecord]:
        now = datetime.now(UTC)
        records: list[MetricRecord] = []

        needs_vacuum = 0
        needs_analyze = 0
        max_unsorted = 0.0
        max_skew = 0.0

        for row in raw_data:
            unsorted = float(row.get("unsorted_pct") or 0.0)
            stats_off = float(row.get("stats_off_pct") or 0.0)
            skew_rows = float(row.get("skew_rows") or 0.0)

            if unsorted >= 20.0:
                needs_vacuum += 1
            if stats_off >= 10.0:
                needs_analyze += 1
            max_unsorted = max(max_unsorted, unsorted)
            max_skew = max(max_skew, skew_rows)

            meta = {
                "database": str(row.get("database_name") or context.database),
                "schema": str(row.get("schema_name") or "public"),
                "table": str(row.get("table_name") or "unknown"),
                "table_id": row.get("table_id"),
                "size_mb": float(row.get("size_mb") or 0.0),
                "diststyle": str(row.get("diststyle") or "UNKNOWN"),
                "sortkey1": str(row.get("sortkey1") or "NONE"),
                "vacuum_sort_benefit_pct": float(row.get("vacuum_sort_benefit_pct") or 0.0),
            }

            records.extend(
                [
                    self.make_record(
                        context,
                        metric_name="table_unsorted_pct",
                        metric_value=unsorted,
                        unit=MetricUnit.PERCENT,
                        timestamp=now,
                        metadata=meta,
                        record_type=RecordType.DETAIL,
                    ),
                    self.make_record(
                        context,
                        metric_name="table_stats_off_pct",
                        metric_value=stats_off,
                        unit=MetricUnit.PERCENT,
                        timestamp=now,
                        metadata=meta,
                        record_type=RecordType.DETAIL,
                    ),
                    self.make_record(
                        context,
                        metric_name="table_skew_rows",
                        metric_value=skew_rows,
                        unit=MetricUnit.COUNT,
                        timestamp=now,
                        metadata=meta,
                        record_type=RecordType.DETAIL,
                    ),
                ]
            )

        records.extend(
            [
                self.make_record(
                    context,
                    metric_name="tables_needing_vacuum_count",
                    metric_value=float(needs_vacuum),
                    unit=MetricUnit.COUNT,
                    timestamp=now,
                    record_type=RecordType.METRIC,
                ),
                self.make_record(
                    context,
                    metric_name="tables_needing_analyze_count",
                    metric_value=float(needs_analyze),
                    unit=MetricUnit.COUNT,
                    timestamp=now,
                    record_type=RecordType.METRIC,
                ),
                self.make_record(
                    context,
                    metric_name="max_table_unsorted_pct",
                    metric_value=round(max_unsorted, 2),
                    unit=MetricUnit.PERCENT,
                    timestamp=now,
                    record_type=RecordType.METRIC,
                ),
                self.make_record(
                    context,
                    metric_name="max_table_skew_rows",
                    metric_value=round(max_skew, 2),
                    unit=MetricUnit.COUNT,
                    timestamp=now,
                    record_type=RecordType.METRIC,
                ),
            ]
        )
        return records
