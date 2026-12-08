"""Read-only SQL builders for alert events, COPY load errors, and database/schema inventory."""

from __future__ import annotations

from redwatch.config import DeploymentType
from redwatch.sql.guard import quote_literal, validate_identifier


def build_alert_events_sql(*, hours: int = 24, limit: int = 100) -> str:
    """Build time-bounded query over STL_ALERT_EVENT_LOG (Provisioned)."""
    win = max(1, min(hours, 168))
    bounded = max(1, min(limit, 500))
    return (
        "SELECT "
        "query AS query_id, "
        "TRIM(event) AS event, "
        "TRIM(solution) AS solution, "
        "MAX(event_time) AS event_time, "
        "COUNT(DISTINCT slice) AS slice_count "
        "FROM stl_alert_event_log "
        f"WHERE event_time >= DATEADD(hour, -{win}, GETDATE()) "
        "GROUP BY query, TRIM(event), TRIM(solution) "
        "ORDER BY event_time DESC "
        f"LIMIT {bounded}"
    )


def build_load_errors_sql(
    *,
    deployment_type: DeploymentType = DeploymentType.PROVISIONED,
    hours: int = 24,
    limit: int = 50,
) -> str:
    """Build time-bounded query over STL_LOAD_ERRORS or SYS_LOAD_ERROR_DETAIL."""
    win = max(1, min(hours, 168))
    bounded = max(1, min(limit, 200))
    if deployment_type == DeploymentType.SERVERLESS:
        return (
            "SELECT "
            "query_id, "
            "COALESCE(table_name, '') AS table_name, "
            "COALESCE(file_name, '') AS filename, "
            "line_number, "
            "COALESCE(column_name, '') AS colname, "
            "error_code AS err_code, "
            "COALESCE(error_message, '') AS err_reason, "
            "start_time AS starttime "
            "FROM sys_load_error_detail "
            f"WHERE start_time >= DATEADD(hour, -{win}, GETDATE()) "
            "ORDER BY start_time DESC "
            f"LIMIT {bounded}"
        )
    return (
        "SELECT "
        "query AS query_id, "
        "TRIM(tbl) AS table_name, "
        "TRIM(filename) AS filename, "
        "line_number, "
        "TRIM(colname) AS colname, "
        "err_code, "
        "TRIM(err_reason) AS err_reason, "
        "starttime "
        "FROM stl_load_errors "
        f"WHERE starttime >= DATEADD(hour, -{win}, GETDATE()) "
        "ORDER BY starttime DESC "
        f"LIMIT {bounded}"
    )


def build_list_databases_sql(*, limit: int = 100) -> str:
    """List Redshift databases from SVV_DATABASES."""
    bounded = max(1, min(limit, 500))
    return (
        "SELECT database_name, COALESCE(database_owner, '') AS database_owner, "
        "COALESCE(database_type, '') AS database_type "
        "FROM svv_databases "
        "ORDER BY database_name ASC "
        f"LIMIT {bounded}"
    )


def build_list_schemas_sql(*, database: str | None = None, limit: int = 200) -> str:
    """List schemas from SVV_SCHEMATA."""
    bounded = max(1, min(limit, 500))
    where = ""
    if database:
        where = f"WHERE database_name = {quote_literal(database)} "
    return (
        "SELECT database_name, schema_name, COALESCE(schema_owner, '') AS schema_owner, "
        "COALESCE(schema_type, '') AS schema_type "
        "FROM svv_schemata "
        f"{where}"
        "ORDER BY database_name, schema_name "
        f"LIMIT {bounded}"
    )


def build_external_tables_sql(*, schema: str | None = None, limit: int = 200) -> str:
    """List Redshift Spectrum external tables from SVV_EXTERNAL_TABLES."""
    bounded = max(1, min(limit, 500))
    where = ""
    if schema:
        clean = validate_identifier(schema, kind="schema")
        where = f"WHERE schemaname = {quote_literal(clean)} "
    return (
        "SELECT schemaname AS schema_name, tablename AS table_name, "
        "COALESCE(location, '') AS location, "
        "COALESCE(input_format, '') AS input_format, "
        "COALESCE(serialization_lib, '') AS serialization_lib "
        "FROM svv_external_tables "
        f"{where}"
        "ORDER BY schemaname, tablename "
        f"LIMIT {bounded}"
    )
