"""Explicit-column SQL builders for Redshift table metadata and physical health."""

from __future__ import annotations

from redwatch.sql.guard import quote_literal, validate_identifier


def build_list_tables_sql(*, schema: str | None = None, limit: int = 500) -> str:
    """List tables from SVV_TABLES without using SELECT *."""
    where = ""
    if schema:
        validate_identifier(schema, kind="schema")
        where = f"WHERE table_schema = {quote_literal(schema)} "
    else:
        where = "WHERE table_schema NOT IN ('pg_catalog', 'information_schema') "
    return (
        "SELECT table_schema AS schema_name, table_name, table_type "
        f"FROM svv_tables {where}"
        "ORDER BY table_schema, table_name "
        f"LIMIT {max(1, int(limit))}"
    )


def build_table_info_sql(
    *,
    schema: str | None = None,
    table: str | None = None,
    limit: int = 500,
) -> str:
    """Build explicit-column SQL against SVV_TABLE_INFO."""
    clauses: list[str] = []
    if schema:
        validate_identifier(schema, kind="schema")
        clauses.append(f'"schema" = {quote_literal(schema)}')
    if table:
        validate_identifier(table, kind="table")
        clauses.append(f'"table" = {quote_literal(table)}')
    where_sql = f"WHERE {' AND '.join(clauses)} " if clauses else ""
    return (
        "SELECT "
        '"schema" AS schema_name, "table" AS table_name, table_id, '
        "COALESCE(size, 0) AS size_mb, "
        "COALESCE(tbl_rows, 0) AS row_count, "
        "COALESCE(pct_used, 0) AS pct_used, "
        "COALESCE(diststyle, 'UNKNOWN') AS diststyle, "
        "sortkey1, COALESCE(sortkey_num, 0) AS sortkey_num, "
        "unsorted AS unsorted_pct, "
        "stats_off AS stats_off_pct, "
        "skew_rows, skew_sortkey1, "
        "vacuum_sort_benefit AS vacuum_sort_benefit_pct, "
        "encoded "
        f"FROM svv_table_info {where_sql}"
        "ORDER BY size_mb DESC "
        f"LIMIT {max(1, int(limit))}"
    )


def build_table_columns_sql(*, schema: str, table: str) -> str:
    """Build explicit-column SQL against SVV_COLUMNS."""
    validate_identifier(schema, kind="schema")
    validate_identifier(table, kind="table")
    return (
        "SELECT "
        "table_schema AS schema_name, table_name, column_name, "
        "ordinal_position, data_type, is_nullable, column_default "
        "FROM svv_columns "
        f"WHERE table_schema = {quote_literal(schema)} "
        f"AND table_name = {quote_literal(table)} "
        "ORDER BY ordinal_position ASC "
        "LIMIT 1000"
    )


def build_slice_diskusage_sql(*, table_id: int) -> str:
    """Build Provisioned SVV_DISKUSAGE skew query for a table_id."""
    return (
        "SELECT slice, COUNT(*) AS used_mb "
        "FROM svv_diskusage "
        f"WHERE tbl = {int(table_id)} "
        "GROUP BY slice "
        "ORDER BY slice ASC "
        "LIMIT 512"
    )
