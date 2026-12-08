-- RedWatch Workload Collector SQL
-- Read-only query summarizing active, queued, completed, failed, and cancelled queries.
SELECT
    COUNT(CASE WHEN LOWER(status) IN ('running', 'planning', 'queued', 'returning') THEN 1 END) AS active_queries,
    COUNT(CASE WHEN LOWER(status) = 'queued' THEN 1 END) AS queued_queries,
    COUNT(CASE WHEN LOWER(status) = 'completed' THEN 1 END) AS completed_queries,
    COUNT(CASE WHEN LOWER(status) = 'failed' THEN 1 END) AS failed_queries,
    COUNT(CASE WHEN LOWER(status) IN ('canceled', 'cancelled') THEN 1 END) AS cancelled_queries,
    COUNT(*) AS total_queries,
    ROUND(COALESCE(AVG(CASE WHEN queue_time > 0 THEN queue_time / 1000000.0 END), 0), 4) AS avg_queue_seconds
FROM sys_query_history
WHERE start_time >= DATEADD(minute, -{lookback_minutes}, GETDATE());
