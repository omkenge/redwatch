"""Table observability collector extracting SVV_TABLE_INFO, SVV_COLUMNS, and skew."""

from __future__ import annotations

from typing import Any

from redwatch.config import DeploymentType, RedwatchConfig
from redwatch.core.base import BaseCollector
from redwatch.core.connection import RedshiftConnection
from redwatch.core.models import TableColumnInfo, TableInfo, TableSkewInfo, TableSortInfo
from redwatch.exceptions import PermissionError, QueryExecutionError
from redwatch.sql import (
    build_list_tables_sql,
    build_slice_diskusage_sql,
    build_table_columns_sql,
    build_table_info_sql,
)


class TableCollector(BaseCollector):
    """Collects table metadata, physical layout, skew, sort status, and columns."""

    name = "tables"

    def __init__(self, connection: RedshiftConnection, config: RedwatchConfig) -> None:
        self._conn = connection
        self._config = config

    @staticmethod
    def _row_to_table_info(row: dict[str, Any]) -> TableInfo:
        diststyle = str(row.get("diststyle") or "UNKNOWN")
        distkey: str | None = None
        if diststyle.upper().startswith("KEY(") and diststyle.endswith(")"):
            distkey = diststyle[4:-1].strip()
        return TableInfo(
            schema_name=str(row.get("schema_name") or "public"),
            table_name=str(row.get("table_name") or "unknown"),
            table_id=int(row["table_id"]) if row.get("table_id") is not None else None,
            size_mb=round(float(row.get("size_mb") or 0.0), 4),
            row_count=int(row.get("row_count") or 0),
            pct_used=round(float(row.get("pct_used") or 0.0), 4),
            diststyle=diststyle,
            distkey=distkey,
            sortkey1=row.get("sortkey1"),
            sortkey_num=int(row.get("sortkey_num") or 0),
            unsorted_pct=(
                round(float(row["unsorted_pct"]), 4)
                if row.get("unsorted_pct") is not None
                else None
            ),
            stats_off_pct=(
                round(float(row["stats_off_pct"]), 4)
                if row.get("stats_off_pct") is not None
                else None
            ),
            skew_rows=(
                round(float(row["skew_rows"]), 4) if row.get("skew_rows") is not None else None
            ),
            skew_sortkey1=(
                round(float(row["skew_sortkey1"]), 4)
                if row.get("skew_sortkey1") is not None
                else None
            ),
            vacuum_sort_benefit_pct=(
                round(float(row["vacuum_sort_benefit_pct"]), 4)
                if row.get("vacuum_sort_benefit_pct") is not None
                else None
            ),
            encoded=row.get("encoded"),
        )

    def list_tables(self, *, schema: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        """List tables from SVV_TABLES."""
        sql = build_list_tables_sql(schema=schema, limit=limit)
        return self._conn.execute_read_only(sql, statement_name="redwatch-list-tables")

    def get_table_stats(
        self,
        *,
        schema: str | None = None,
        table: str | None = None,
        limit: int = 500,
    ) -> list[TableInfo]:
        """Retrieve physical statistics for tables via SVV_TABLE_INFO."""
        sql = build_table_info_sql(schema=schema, table=table, limit=limit)
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-table-stats")
        return [self._row_to_table_info(r) for r in rows]

    def get_table_size(self, schema: str, table: str) -> TableInfo | None:
        """Retrieve size and row count metadata for a single table."""
        stats = self.get_table_stats(schema=schema, table=table, limit=1)
        return stats[0] if stats else None

    def get_table_distribution(self, schema: str, table: str) -> dict[str, Any]:
        """Return distribution style and distribution key for a table."""
        info = self.get_table_size(schema, table)
        if info is None:
            return {"schema": schema, "table": table, "diststyle": None, "distkey": None}
        return {
            "schema": info.schema_name,
            "table": info.table_name,
            "diststyle": info.diststyle,
            "distkey": info.distkey,
            "skew_rows": info.skew_rows,
        }

    def get_table_sort_info(self, schema: str, table: str) -> TableSortInfo | None:
        """Return sort key, unsorted %, and stats staleness for a table."""
        info = self.get_table_size(schema, table)
        if info is None:
            return None
        return TableSortInfo(
            schema_name=info.schema_name,
            table_name=info.table_name,
            sortkey1=info.sortkey1,
            sortkey_num=info.sortkey_num,
            unsorted_pct=info.unsorted_pct,
            stats_off_pct=info.stats_off_pct,
            vacuum_sort_benefit_pct=info.vacuum_sort_benefit_pct,
        )

    def get_table_skew(self, schema: str, table: str) -> TableSkewInfo | None:
        """Return distribution skew metrics, enriching with SVV_DISKUSAGE on Provisioned."""
        info = self.get_table_size(schema, table)
        if info is None:
            return None
        min_mb: float | None = None
        max_mb: float | None = None
        avg_mb: float | None = None
        ratio: float | None = None

        if (
            self._config.deployment_type == DeploymentType.PROVISIONED
            and info.table_id is not None
        ):
            try:
                slice_rows = self._conn.execute_read_only(
                    build_slice_diskusage_sql(table_id=info.table_id),
                    statement_name="redwatch-slice-skew",
                )
                sizes = [float(r.get("used_mb") or 0.0) for r in slice_rows]
                if sizes:
                    min_mb = round(min(sizes), 4)
                    max_mb = round(max(sizes), 4)
                    avg_mb = round(sum(sizes) / len(sizes), 4)
                    if avg_mb > 0:
                        ratio = round(max_mb / avg_mb, 4)
            except (PermissionError, QueryExecutionError):
                pass

        return TableSkewInfo(
            schema_name=info.schema_name,
            table_name=info.table_name,
            diststyle=info.diststyle,
            skew_rows=info.skew_rows,
            skew_sortkey1=info.skew_sortkey1,
            min_slice_mb=min_mb,
            max_slice_mb=max_mb,
            avg_slice_mb=avg_mb,
            slice_skew_ratio=ratio,
        )

    def get_table_columns(self, schema: str, table: str) -> list[TableColumnInfo]:
        """Return ordered column metadata from SVV_COLUMNS."""
        sql = build_table_columns_sql(schema=schema, table=table)
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-table-columns")
        return [
            TableColumnInfo(
                schema_name=str(r.get("schema_name") or schema),
                table_name=str(r.get("table_name") or table),
                column_name=str(r.get("column_name") or ""),
                ordinal_position=int(r.get("ordinal_position") or 0),
                data_type=str(r.get("data_type") or ""),
                is_nullable=str(r.get("is_nullable") or "YES").upper() == "YES",
                column_default=r.get("column_default"),
            )
            for r in rows
        ]

    def collect(self, *, schema: str | None = None, limit: int = 500) -> list[TableInfo]:
        return self.get_table_stats(schema=schema, limit=limit)
