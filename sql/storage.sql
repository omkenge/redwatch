-- RedWatch Storage Collector SQL
-- Read-only query against Amazon Redshift SVV_TABLE_INFO.
-- Returns per-table storage allocation (MB) and row counts for the connected database.
SELECT
    "database" AS database_name,
    "schema" AS schema_name,
    table_id,
    "table" AS table_name,
    COALESCE(size, 0) AS size_mb,
    COALESCE(tbl_rows, 0) AS row_count,
    COALESCE(pct_used, 0) AS pct_used
FROM svv_table_info
ORDER BY size_mb DESC
LIMIT {limit};
