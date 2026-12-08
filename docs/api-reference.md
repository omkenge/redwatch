# API Reference (`RedshiftWatch`)

- **Connectivity & Capabilities**: `test_connection()`, `get_capabilities(probe_permissions=False)`, `close()`
- **Cluster**: `get_cluster_info()`, `get_cluster_metrics(hours=24, period=300)`, `get_cpu_utilization(hours=24)`, `get_storage_utilization()`, `get_connection_metrics()`, `get_serverless_metrics()`, `inspect_cluster(hours=24)`
- **Queries**: `get_query_history(...)`, `get_slow_queries(hours=24, threshold_seconds=60)`, `get_failed_queries(hours=24)`, `get_running_queries()`, `get_query_details(query_id)`, `get_expensive_queries(hours=24, limit=20)`, `get_query_execution_stats(query_id, include_explain=False)`, `analyze_query(query_id, include_explain=False)`
- **Tables**: `list_tables(schema=None)`, `get_table_stats(schema=None)`, `get_table_size(schema, table)`, `get_table_distribution(schema, table)`, `get_table_sort_info(schema, table)`, `get_table_skew(schema, table)`, `get_table_columns(schema, table)`, `inspect_table(schema, table, depth="deep")`
- **Storage**: `get_storage_summary()`, `get_largest_tables(limit=20)`, `get_table_growth(schema, table)`, `get_storage_trends(hours=168)`, `inspect_storage()`
- **Workload**: `get_wlm_metrics(hours=24)`, `get_queue_statistics(hours=24)`, `get_workload_summary(hours=24)`, `analyze_workload(hours=24)`
- **Intelligence & History**: `configure_rules({...})`, `register_rule(rule)`, `detect_anomalies(hours=24)`, `record_snapshot(hours=24)`, `compare_query_performance(query_id, current_window="24h", baseline_window="7d")`
- **Exporters**: `export_json(report, path)`, `export_parquet(records, path)`, `to_dataframe(records)`, `report.to_dict()`, `report.to_json()`, `report.to_dataframe()`
