"""SQL builders for Redshift storage footprint analysis."""

from __future__ import annotations


def build_storage_tables_sql(*, limit: int = 500) -> str:
    """Retrieve per-table storage allocation ordered by largest tables first."""
    return (
        "SELECT "
        '"database" AS database_name, "schema" AS schema_name, '
        'table_id, "table" AS table_name, '
        "COALESCE(size, 0) AS size_mb, "
        "COALESCE(tbl_rows, 0) AS row_count, "
        "COALESCE(pct_used, 0) AS pct_used, "
        "COALESCE(diststyle, 'UNKNOWN') AS diststyle, "
        "sortkey1, unsorted AS unsorted_pct, stats_off AS stats_off_pct, skew_rows "
        "FROM svv_table_info "
        "ORDER BY size_mb DESC "
        f"LIMIT {max(1, int(limit))}"
    )
