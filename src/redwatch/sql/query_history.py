"""Time-bounded, column-explicit SQL builders for Redshift query observability."""

from __future__ import annotations

from redwatch.sql.guard import quote_literal, validate_identifier


def build_sys_query_history_sql(
    *,
    hours: int = 24,
    limit: int = 200,
    min_duration_seconds: float | None = None,
    user_id: int | None = None,
    database: str | None = None,
    query_type: str | None = None,
    status: str | None = None,
    statuses: tuple[str, ...] | None = None,
    query_id: int | None = None,
) -> str:
    """Build explicit-column read-only SQL against unified SYS_QUERY_HISTORY."""
    clauses = [f"start_time >= DATEADD(hour, -{max(1, int(hours))}, GETDATE())"]
    if min_duration_seconds is not None and min_duration_seconds > 0:
        min_us = int(min_duration_seconds * 1_000_000)
        clauses.append(f"COALESCE(execution_time, 0) >= {min_us}")
    if user_id is not None:
        clauses.append(f"user_id = {int(user_id)}")
    if database:
        validate_identifier(database, kind="database")
        clauses.append(f"LOWER(database_name) = LOWER({quote_literal(database)})")
    if query_type:
        clauses.append(f"UPPER(query_type) = UPPER({quote_literal(query_type)})")
    if status:
        clauses.append(f"LOWER(status) = LOWER({quote_literal(status)})")
    if statuses:
        quoted = ", ".join(quote_literal(s.lower()) for s in statuses)
        clauses.append(f"LOWER(status) IN ({quoted})")
    if query_id is not None:
        clauses.append(f"query_id = {int(query_id)}")

    where_sql = " AND ".join(clauses)
    return (
        "SELECT "
        "query_id, user_id, database_name, session_id, transaction_id, "
        "query_type, status, start_time, end_time, "
        "ROUND(COALESCE(execution_time, 0) / 1000000.0, 4) AS execution_seconds, "
        "ROUND(COALESCE(queue_time, 0) / 1000000.0, 4) AS queue_seconds, "
        "ROUND(COALESCE(compile_time, 0) / 1000000.0, 4) AS planning_seconds, "
        "ROUND(COALESCE(elapsed_time, COALESCE(execution_time, 0)) / 1000000.0, 4) "
        "AS elapsed_seconds, "
        "COALESCE(returned_rows, 0) AS returned_rows, "
        "COALESCE(returned_bytes, 0) AS returned_bytes, "
        "error_message, query_text "
        f"FROM sys_query_history WHERE {where_sql} "
        "ORDER BY execution_time DESC "
        f"LIMIT {max(1, int(limit))}"
    )


def build_running_queries_sql(*, limit: int = 100) -> str:
    """Build SQL for currently running or queued queries on SYS_QUERY_HISTORY."""
    return (
        "SELECT "
        "query_id, user_id, database_name, session_id, transaction_id, "
        "query_type, status, start_time, end_time, "
        "ROUND(COALESCE(execution_time, 0) / 1000000.0, 4) AS execution_seconds, "
        "ROUND(COALESCE(queue_time, 0) / 1000000.0, 4) AS queue_seconds, "
        "ROUND(COALESCE(elapsed_time, 0) / 1000000.0, 4) AS elapsed_seconds, "
        "query_text "
        "FROM sys_query_history "
        "WHERE LOWER(status) IN ('running', 'planning', 'queued', 'returning') "
        "ORDER BY start_time ASC "
        f"LIMIT {max(1, int(limit))}"
    )


def build_inflight_provisioned_sql(*, limit: int = 100) -> str:
    """Fallback SQL for Provisioned STV_INFLIGHT running queries."""
    return (
        "SELECT "
        "query AS query_id, userid AS user_id, slice AS session_id, "
        "xid AS transaction_id, starttime AS start_time, "
        "ROUND(DATEDIFF(microsecond, starttime, GETDATE()) / 1000000.0, 4) AS execution_seconds, "
        "TRIM(text) AS query_text "
        "FROM stv_inflight "
        "ORDER BY starttime ASC "
        f"LIMIT {max(1, int(limit))}"
    )


def build_expensive_queries_sql(*, hours: int = 24, limit: int = 20) -> str:
    """Build SQL ranking expensive queries by scan volume, spill, and execution time."""
    return (
        "SELECT "
        "qh.query_id, qh.user_id, qh.database_name, qh.query_type, qh.status, "
        "qh.start_time, qh.end_time, "
        "ROUND(COALESCE(qh.execution_time, 0) / 1000000.0, 4) AS execution_seconds, "
        "ROUND(COALESCE(qh.queue_time, 0) / 1000000.0, 4) AS queue_seconds, "
        "ROUND(COALESCE(qh.elapsed_time, 0) / 1000000.0, 4) AS elapsed_seconds, "
        "COALESCE(qh.returned_rows, 0) AS returned_rows, "
        "COALESCE(qh.returned_bytes, 0) AS returned_bytes, "
        "COALESCE(SUM(qd.input_bytes), 0) AS scanned_bytes, "
        "COALESCE(SUM(qd.spilled_block_local_disk), 0) "
        "+ COALESCE(SUM(qd.spilled_block_remote_disk), 0) AS spill_mb, "
        "MAX(CASE WHEN qd.is_diskbased THEN 1 ELSE 0 END) AS is_disk_based, "
        "qh.query_text "
        "FROM sys_query_history qh "
        "LEFT JOIN sys_query_detail qd ON qh.query_id = qd.query_id "
        f"WHERE qh.start_time >= DATEADD(hour, -{max(1, int(hours))}, GETDATE()) "
        "GROUP BY qh.query_id, qh.user_id, qh.database_name, qh.query_type, qh.status, "
        "qh.start_time, qh.end_time, qh.execution_time, qh.queue_time, qh.elapsed_time, "
        "qh.returned_rows, qh.returned_bytes, qh.query_text "
        "ORDER BY scanned_bytes DESC, spill_mb DESC, execution_seconds DESC "
        f"LIMIT {max(1, int(limit))}"
    )
