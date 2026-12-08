-- RedWatch Query Resource Collector SQL
-- Read-only query joining SYS_QUERY_HISTORY and SYS_QUERY_DETAIL (Provisioned & Serverless).
SELECT
    qh.query_id,
    qh.database_name,
    qh.user_id,
    qh.query_type,
    qh.status,
    COALESCE(SUM(qd.input_bytes), 0) AS scan_bytes,
    COALESCE(SUM(qd.output_bytes), 0) AS output_bytes,
    COALESCE(SUM(qd.blocks_read), 0) AS blocks_read,
    COALESCE(SUM(qd.blocks_write), 0) AS blocks_write,
    COALESCE(SUM(qd.spilled_block_local_disk), 0) AS spilled_local_blocks,
    COALESCE(SUM(qd.spilled_block_remote_disk), 0) AS spilled_remote_blocks,
    COALESCE(SUM(qd.duration), 0) AS step_duration_us,
    MAX(CASE WHEN qd.is_diskbased THEN 1 ELSE 0 END) AS is_diskbased
FROM sys_query_history qh
JOIN sys_query_detail qd ON qh.query_id = qd.query_id
WHERE qh.start_time >= DATEADD(minute, -{lookback_minutes}, GETDATE())
GROUP BY qh.query_id, qh.database_name, qh.user_id, qh.query_type, qh.status
ORDER BY
    (COALESCE(SUM(qd.spilled_block_local_disk), 0) + COALESCE(SUM(qd.spilled_block_remote_disk), 0)) DESC,
    scan_bytes DESC
LIMIT {top_n};
