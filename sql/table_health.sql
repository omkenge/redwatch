-- RedWatch Table Health Collector SQL
-- Read-only query against SVV_TABLE_INFO for unsorted percentage, stats freshness, and skew.
SELECT
    "database" AS database_name,
    "schema" AS schema_name,
    table_id,
    "table" AS table_name,
    COALESCE(size, 0) AS size_mb,
    COALESCE(unsorted, 0) AS unsorted_pct,
    COALESCE(stats_off, 0) AS stats_off_pct,
    COALESCE(skew_rows, 0) AS skew_rows,
    COALESCE(skew_sortkey1, 0) AS skew_sortkey1,
    COALESCE(vacuum_sort_benefit, 0) AS vacuum_sort_benefit_pct,
    COALESCE(diststyle, 'UNKNOWN') AS diststyle,
    COALESCE(sortkey1, 'NONE') AS sortkey1
FROM svv_table_info
ORDER BY GREATEST(COALESCE(unsorted, 0), COALESCE(stats_off, 0)) DESC, size_mb DESC
LIMIT {limit};
