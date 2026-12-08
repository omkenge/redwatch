"""Read-only SQL builders for sessions, locks, transactions, and user consumption."""

from __future__ import annotations

from redwatch.config import DeploymentType


def build_active_sessions_sql(
    *,
    deployment_type: DeploymentType = DeploymentType.PROVISIONED,
    limit: int = 100,
) -> str:
    """Build SQL for active Redshift sessions from STV_SESSIONS or SYS_SESSION_HISTORY."""
    bounded = max(1, min(limit, 500))
    if deployment_type == DeploymentType.PROVISIONED:
        return (
            "SELECT process AS process_id, user_name, db_name AS database_name, "
            "starttime AS start_time, remotehost, 'active' AS status "
            "FROM stv_sessions "
            "ORDER BY starttime DESC "
            f"LIMIT {bounded}"
        )
    return (
        "SELECT session_id, user_id, database_name, status, start_time "
        "FROM sys_session_history "
        "WHERE LOWER(status) = 'active' "
        "ORDER BY start_time DESC "
        f"LIMIT {bounded}"
    )


def build_locks_sql(*, blocking_only: bool = False, limit: int = 100) -> str:
    """Build SQL for active/waiting locks via SVV_TRANSACTIONS and PG_CLASS (Provisioned)."""
    bounded = max(1, min(limit, 500))
    where = "WHERE t.granted = 'f'" if blocking_only else "WHERE t.relation IS NOT NULL"
    return (
        "SELECT "
        "t.pid, "
        "t.txn_id AS transaction_id, "
        "t.relation AS relation_id, "
        "COALESCE(n.nspname, '') AS schema_name, "
        "COALESCE(c.relname, '') AS table_name, "
        "t.lock_mode, "
        "CASE WHEN LOWER(CAST(t.granted AS VARCHAR)) IN ('t', 'true', '1') "
        "THEN TRUE ELSE FALSE END AS granted, "
        "COALESCE(t.txn_owner, '') AS user_name "
        "FROM svv_transactions t "
        "LEFT JOIN pg_class c ON c.oid = t.relation "
        "LEFT JOIN pg_namespace n ON n.oid = c.relnamespace "
        f"{where} "
        "ORDER BY granted ASC, t.txn_start ASC "
        f"LIMIT {bounded}"
    )


def build_user_workload_sql(*, hours: int = 24, limit: int = 50) -> str:
    """Build aggregated resource consumption by user_id and database_name."""
    win = max(1, min(hours, 168))
    bounded = max(1, min(limit, 200))
    return (
        "SELECT "
        "user_id, "
        "COALESCE(database_name, '') AS database_name, "
        "COUNT(*) AS query_count, "
        "COUNT(CASE WHEN LOWER(status) IN ('failed', 'canceled', 'cancelled') THEN 1 END) "
        "AS failed_count, "
        "ROUND(COALESCE(AVG(execution_time / 1000000.0), 0), 4) AS avg_execution_seconds, "
        "ROUND(COALESCE(MAX(execution_time / 1000000.0), 0), 4) AS max_execution_seconds, "
        "ROUND(COALESCE(SUM(scanned_bytes), 0) / 1048576.0, 2) AS total_scanned_mb, "
        "ROUND(COALESCE(SUM(spill_mb), 0), 2) AS total_spill_mb "
        "FROM sys_query_history "
        f"WHERE start_time >= DATEADD(hour, -{win}, GETDATE()) "
        "GROUP BY user_id, database_name "
        "ORDER BY max_execution_seconds DESC, query_count DESC "
        f"LIMIT {bounded}"
    )
