-- RedWatch Query Performance Collector SQL
-- Read-only query against unified SYS_QUERY_HISTORY (Provisioned & Serverless).
SELECT
    query_id,
    database_name,
    user_id,
    query_type,
    status,
    start_time,
    end_time,
    ROUND(COALESCE(execution_time, 0) / 1000000.0, 4) AS execution_seconds,
    ROUND(COALESCE(queue_time, 0) / 1000000.0, 4) AS queue_seconds,
    ROUND(COALESCE(elapsed_time, 0) / 1000000.0, 4) AS elapsed_seconds,
    COALESCE(returned_rows, 0) AS returned_rows,
    COALESCE(returned_bytes, 0) AS returned_bytes,
    query_text
FROM sys_query_history
WHERE start_time >= DATEADD(minute, -{lookback_minutes}, GETDATE())
  AND LOWER(status) IN ('completed', 'failed', 'canceled', 'cancelled')
ORDER BY execution_time DESC
LIMIT {top_n};
