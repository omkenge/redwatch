-- RedWatch Redshift KPI Collector SQL
-- Read-only query computing VP, Data Engineering, DBA, and FinOps KPIs
-- across unified SYS_QUERY_HISTORY and SYS_QUERY_DETAIL (Provisioned & Serverless).
WITH query_detail_agg AS (
    SELECT
        query_id,
        COALESCE(SUM(input_bytes), 0) AS scan_bytes,
        COALESCE(SUM(spilled_block_local_disk), 0) + COALESCE(SUM(spilled_block_remote_disk), 0) AS spilled_blocks,
        MAX(CASE WHEN is_diskbased THEN 1 ELSE 0 END) AS is_diskbased
    FROM sys_query_detail
    GROUP BY query_id
),
scoped_queries AS (
    SELECT
        qh.query_id,
        qh.user_id,
        UPPER(COALESCE(qh.query_type, 'OTHER')) AS query_type,
        LOWER(COALESCE(qh.status, 'unknown')) AS status,
        COALESCE(qh.execution_time, 0) AS execution_us,
        COALESCE(qh.queue_time, 0) AS queue_us,
        COALESCE(qh.elapsed_time, COALESCE(qh.execution_time, 0)) AS elapsed_us,
        COALESCE(qh.returned_rows, 0) AS returned_rows,
        COALESCE(qd.scan_bytes, 0) AS scan_bytes,
        COALESCE(qd.spilled_blocks, 0) AS spilled_blocks,
        COALESCE(qd.is_diskbased, 0) AS is_diskbased
    FROM sys_query_history qh
    LEFT JOIN query_detail_agg qd ON qh.query_id = qd.query_id
    WHERE qh.start_time >= DATEADD(minute, -{lookback_minutes}, GETDATE())
),
finished_queries AS (
    SELECT *
    FROM scoped_queries
    WHERE status IN ('completed', 'failed', 'canceled', 'cancelled')
)
SELECT
    COUNT(*) AS total_finished_queries,
    COUNT(CASE WHEN status = 'completed' THEN 1 END) AS completed_queries,
    COUNT(CASE WHEN status IN ('failed', 'canceled', 'cancelled') THEN 1 END) AS unsuccessful_queries,
    COUNT(CASE WHEN status = 'completed' AND execution_us <= {sla_us} THEN 1 END) AS sla_met_queries,
    ROUND(COALESCE(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY execution_us / 1000000.0), 0), 4) AS p95_execution_seconds,
    ROUND(COALESCE(PERCENTILE_CONT(0.99) WITHIN GROUP (ORDER BY execution_us / 1000000.0), 0), 4) AS p99_execution_seconds,
    COALESCE(SUM(queue_us), 0) AS total_queue_us,
    COALESCE(SUM(elapsed_us), 0) AS total_elapsed_us,
    COUNT(CASE WHEN query_type IN ('COPY', 'UNLOAD', 'INSERT', 'UPDATE', 'DELETE', 'MERGE', 'CTAS') THEN 1 END) AS etl_queries,
    COUNT(CASE WHEN query_type IN ('COPY', 'UNLOAD', 'INSERT', 'UPDATE', 'DELETE', 'MERGE', 'CTAS') AND status = 'failed' THEN 1 END) AS etl_failed_queries,
    ROUND(COALESCE(AVG(CASE WHEN query_type IN ('COPY', 'UNLOAD', 'INSERT', 'UPDATE', 'DELETE', 'MERGE', 'CTAS') THEN execution_us / 1000000.0 END), 0), 4) AS etl_avg_duration_seconds,
    COUNT(CASE WHEN query_type = 'SELECT' THEN 1 END) AS select_queries,
    COUNT(DISTINCT user_id) AS active_distinct_users,
    COUNT(CASE WHEN is_diskbased = 1 OR spilled_blocks > 0 THEN 1 END) AS spill_queries,
    COUNT(CASE WHEN returned_rows = 0 AND scan_bytes >= {high_scan_bytes} THEN 1 END) AS zero_row_heavy_scan_queries,
    COALESCE(SUM(scan_bytes), 0) AS total_scan_bytes,
    COALESCE(SUM(CASE WHEN status IN ('failed', 'canceled', 'cancelled') THEN scan_bytes ELSE 0 END), 0) AS wasted_scan_bytes
FROM finished_queries;
