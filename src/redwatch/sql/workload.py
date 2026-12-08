"""SQL builders for Redshift WLM, queue metrics, and storage analysis."""

from __future__ import annotations


def build_workload_summary_sql(*, hours: int = 24) -> str:
    """Aggregate workload concurrency, failures, queue wait, and P95 latency."""
    return (
        "SELECT "
        "COUNT(*) AS total_queries, "
        "COUNT(CASE WHEN LOWER(status) IN ('running', 'planning', 'returning') THEN 1 END) "
        "AS running_queries, "
        "COUNT(CASE WHEN LOWER(status) = 'queued' THEN 1 END) AS queued_queries, "
        "COUNT(CASE WHEN LOWER(status) = 'completed' THEN 1 END) AS completed_queries, "
        "COUNT(CASE WHEN LOWER(status) = 'failed' THEN 1 END) AS failed_queries, "
        "COUNT(CASE WHEN LOWER(status) IN ('canceled', 'cancelled') THEN 1 END) "
        "AS cancelled_queries, "
        "ROUND(COALESCE(AVG(execution_time / 1000000.0), 0), 4) AS avg_execution_seconds, "
        "ROUND(COALESCE(PERCENTILE_CONT(0.95) WITHIN GROUP "
        "(ORDER BY execution_time / 1000000.0), 0), 4) AS p95_execution_seconds, "
        "ROUND(COALESCE(AVG(CASE WHEN queue_time > 0 THEN queue_time / 1000000.0 END), 0), 4) "
        "AS avg_queue_seconds, "
        "ROUND(COALESCE(MAX(queue_time / 1000000.0), 0), 4) AS max_queue_seconds "
        "FROM sys_query_history "
        f"WHERE start_time >= DATEADD(hour, -{max(1, int(hours))}, GETDATE())"
    )


def build_provisioned_wlm_queue_sql(*, hours: int = 24) -> str:
    """Build Provisioned STL_WLM_QUERY service-class breakdown."""
    return (
        "SELECT "
        "service_class, "
        "COUNT(*) AS query_count, "
        "COUNT(CASE WHEN final_state = 'Completed' THEN 1 END) AS completed_count, "
        "COUNT(CASE WHEN final_state != 'Completed' THEN 1 END) AS failed_count, "
        "ROUND(COALESCE(AVG(total_exec_time / 1000000.0), 0), 4) AS avg_execution_seconds, "
        "ROUND(COALESCE(AVG(total_queue_time / 1000000.0), 0), 4) AS avg_queue_seconds, "
        "ROUND(COALESCE(MAX(total_queue_time / 1000000.0), 0), 4) AS max_queue_seconds "
        "FROM stl_wlm_query "
        f"WHERE exec_start_time >= DATEADD(hour, -{max(1, int(hours))}, GETDATE()) "
        "GROUP BY service_class "
        "ORDER BY query_count DESC "
        "LIMIT 50"
    )


def build_serverless_workload_breakdown_sql(*, hours: int = 24) -> str:
    """Group Serverless workload behavior by query_type using SYS_QUERY_HISTORY."""
    return (
        "SELECT "
        "COALESCE(query_type, 'OTHER') AS service_class, "
        "COUNT(*) AS query_count, "
        "COUNT(CASE WHEN LOWER(status) = 'completed' THEN 1 END) AS completed_count, "
        "COUNT(CASE WHEN LOWER(status) IN ('failed', 'canceled', 'cancelled') THEN 1 END) "
        "AS failed_count, "
        "ROUND(COALESCE(AVG(execution_time / 1000000.0), 0), 4) AS avg_execution_seconds, "
        "ROUND(COALESCE(AVG(queue_time / 1000000.0), 0), 4) AS avg_queue_seconds, "
        "ROUND(COALESCE(MAX(queue_time / 1000000.0), 0), 4) AS max_queue_seconds "
        "FROM sys_query_history "
        f"WHERE start_time >= DATEADD(hour, -{max(1, int(hours))}, GETDATE()) "
        "GROUP BY query_type "
        "ORDER BY query_count DESC "
        "LIMIT 50"
    )
