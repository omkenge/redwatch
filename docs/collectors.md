# Collectors Reference

RedWatch uses a plugin-based `CollectorRegistry`. Every collector inherits `BaseCollector`, validates context, executes read-only queries/APIs, and transforms results into `MetricRecord` objects.

| Collector | SQL File | Sources | Primary Metrics |
|---|---|---|---|
| `storage` | `sql/storage.sql` | `SVV_TABLE_INFO` | `total_storage_gb`, `database_storage_gb`, `schema_storage_gb`, `total_row_count`, `table_count`, `table_storage_gb` (detail) |
| `query_performance` | `sql/query_performance.sql` | `SYS_QUERY_HISTORY` | `slow_queries_analyzed`, `query_duration_seconds` (`_avg`, `_p50`, `_p95`, `_max`), `query_queue_seconds`, `query_returned_bytes` |
| `query_resource` | `sql/query_resource.sql` | `SYS_QUERY_HISTORY`, `SYS_QUERY_DETAIL` | `total_scan_mb`, `total_disk_spill_mb`, `disk_spill_queries_count`, `query_scan_mb` (detail), `query_disk_spill_mb` (detail) |
| `cluster_health` | `sql/cluster_health_probe.sql` | CloudWatch (`AWS/Redshift` or `AWS/Redshift-Serverless`) + `SYS_SESSION_HISTORY` | `cpu_utilization_pct`, `storage_utilization_pct`, `database_connections`, `cluster_health_status`, `compute_capacity_rpus`, `active_sessions` |
| `workload` | `sql/workload.sql` | `SYS_QUERY_HISTORY` | `active_queries_count`, `queued_queries_count`, `completed_queries_count`, `failed_queries_count`, `cancelled_queries_count`, `query_throughput_per_min`, `query_failure_rate_pct`, `avg_queue_seconds` |
| `table_health` | `sql/table_health.sql` | `SVV_TABLE_INFO` | `tables_needing_vacuum_count`, `tables_needing_analyze_count`, `max_table_unsorted_pct`, `max_table_skew_rows`, per-table detail rows |

## Enabling / Disabling Collectors

Toggle any collector independently in `redwatch.yaml`:

```yaml
collectors:
  table_health:
    enabled: false
```

Or via environment variable: `REDWATCH_ENABLED_COLLECTORS=storage,cluster_health,workload`.
Disabled collectors are never queried and appear with a "Data Unavailable" notice on the CloudWatch dashboard.
