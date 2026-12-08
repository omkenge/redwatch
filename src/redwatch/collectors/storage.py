"""Storage observability collector analyzing SVV_TABLE_INFO storage footprint."""

from __future__ import annotations

from collections import defaultdict

from redwatch.collectors.tables import TableCollector
from redwatch.config import RedwatchConfig
from redwatch.core.base import BaseCollector
from redwatch.core.connection import RedshiftConnection
from redwatch.core.models import StorageSummary, TableInfo
from redwatch.sql import build_storage_tables_sql


class StorageCollector(BaseCollector):
    """Collects database, schema, and table-level storage utilization."""

    name = "storage"

    def __init__(self, connection: RedshiftConnection, config: RedwatchConfig) -> None:
        self._conn = connection
        self._config = config

    def get_storage_summary(self, *, top_n_largest: int = 20, limit: int = 500) -> StorageSummary:
        """Compute total, per-schema, and per-database storage utilization."""
        sql = build_storage_tables_sql(limit=max(top_n_largest, limit))
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-storage-summary")

        total_mb = 0.0
        total_rows = 0
        by_schema: dict[str, float] = defaultdict(float)
        by_db: dict[str, float] = defaultdict(float)
        tables: list[TableInfo] = []

        for idx, row in enumerate(rows):
            size_mb = float(row.get("size_mb") or 0.0)
            schema_name = str(row.get("schema_name") or "public")
            db_name = str(row.get("database_name") or self._config.database)
            row_count = int(row.get("row_count") or 0)
            total_mb += size_mb
            total_rows += row_count
            by_schema[schema_name] += size_mb
            by_db[db_name] += size_mb
            if idx < top_n_largest:
                tables.append(TableCollector._row_to_table_info(row))

        return StorageSummary(
            total_size_mb=round(total_mb, 4),
            total_size_gb=round(total_mb / 1024.0, 4),
            total_rows=total_rows,
            table_count=len(rows),
            schema_count=len(by_schema),
            by_schema_mb={k: round(v, 4) for k, v in sorted(by_schema.items())},
            by_database_mb={k: round(v, 4) for k, v in sorted(by_db.items())},
            largest_tables=tables,
        )

    def get_largest_tables(self, *, limit: int = 20) -> list[TableInfo]:
        """Return the largest Redshift tables ordered by size_mb descending."""
        sql = build_storage_tables_sql(limit=limit)
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-largest-tables")
        return [TableCollector._row_to_table_info(row) for row in rows]

    def collect(self, *, limit: int = 500) -> StorageSummary:
        return self.get_storage_summary(limit=limit)
