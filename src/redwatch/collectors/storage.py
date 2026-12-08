"""StorageCollector: collects total, database, schema, and table storage metrics."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from redwatch.collectors.base import SqlCollectorBase
from redwatch.core.interfaces import CollectorContext
from redwatch.core.models import MetricRecord, MetricUnit, RecordType


class StorageCollector(SqlCollectorBase):
    """Collects table, schema, database, and total Redshift storage utilization."""

    name = "storage"
    version = "1.0.0"
    required_permissions = (
        "redshift-data:ExecuteStatement",
        "redshift-data:DescribeStatement",
        "redshift-data:GetStatementResult",
        "SQL: SELECT ON svv_table_info",
    )

    def collect(self, context: CollectorContext) -> list[dict[str, Any]]:
        limit = int(context.settings.get("top_n_tables", 25))
        # Fetch up to max(limit, 500) rows so total & schema storage aggregates remain accurate
        fetch_limit = max(limit, 500)
        return self._run_capability_sql(context, params={"limit": fetch_limit})

    def transform(
        self,
        raw_data: list[dict[str, Any]],
        context: CollectorContext,
    ) -> list[MetricRecord]:
        now = datetime.now(UTC)
        top_n = int(context.settings.get("top_n_tables", 25))
        max_schemas = int(context.settings.get("max_schema_dimensions", 50))

        total_mb = 0.0
        total_rows = 0
        schema_mb: dict[str, float] = defaultdict(float)
        db_mb: dict[str, float] = defaultdict(float)
        records: list[MetricRecord] = []

        for idx, row in enumerate(raw_data):
            db_name = str(row.get("database_name") or context.database)
            schema_name = str(row.get("schema_name") or "public")
            table_name = str(row.get("table_name") or "unknown")
            size_mb = float(row.get("size_mb") or 0.0)
            row_count = int(row.get("row_count") or 0)
            pct_used = float(row.get("pct_used") or 0.0)

            total_mb += size_mb
            total_rows += row_count
            schema_mb[schema_name] += size_mb
            db_mb[db_name] += size_mb

            if idx < top_n:
                records.append(
                    self.make_record(
                        context,
                        metric_name="table_storage_gb",
                        metric_value=round(size_mb / 1024.0, 4),
                        unit=MetricUnit.GIGABYTES,
                        timestamp=now,
                        metadata={
                            "database": db_name,
                            "schema": schema_name,
                            "table": table_name,
                            "table_id": row.get("table_id"),
                            "row_count": row_count,
                            "pct_used": pct_used,
                        },
                        record_type=RecordType.DETAIL,
                    )
                )

        records.append(
            self.make_record(
                context,
                metric_name="total_storage_gb",
                metric_value=round(total_mb / 1024.0, 4),
                unit=MetricUnit.GIGABYTES,
                timestamp=now,
                metadata={"table_count": len(raw_data)},
                record_type=RecordType.METRIC,
            )
        )
        records.append(
            self.make_record(
                context,
                metric_name="total_row_count",
                metric_value=float(total_rows),
                unit=MetricUnit.COUNT,
                timestamp=now,
                record_type=RecordType.METRIC,
            )
        )
        records.append(
            self.make_record(
                context,
                metric_name="table_count",
                metric_value=float(len(raw_data)),
                unit=MetricUnit.COUNT,
                timestamp=now,
                record_type=RecordType.METRIC,
            )
        )

        for db_name, mb_val in sorted(db_mb.items()):
            records.append(
                self.make_record(
                    context,
                    metric_name="database_storage_gb",
                    metric_value=round(mb_val / 1024.0, 4),
                    unit=MetricUnit.GIGABYTES,
                    timestamp=now,
                    metadata={"database": db_name},
                    record_type=RecordType.METRIC,
                )
            )

        # Bound schema dimension cardinality sorted by largest schemas first
        top_schemas = sorted(schema_mb.items(), key=lambda kv: kv[1], reverse=True)[:max_schemas]
        for schema_name, mb_val in top_schemas:
            records.append(
                self.make_record(
                    context,
                    metric_name="schema_storage_gb",
                    metric_value=round(mb_val / 1024.0, 4),
                    unit=MetricUnit.GIGABYTES,
                    timestamp=now,
                    extra_dimensions={"Schema": schema_name},
                    metadata={"schema": schema_name},
                    record_type=RecordType.METRIC,
                )
            )

        return records
