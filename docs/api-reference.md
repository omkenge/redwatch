# API Reference (`RedshiftWatch`)

All domains can be accessed either directly (`rw.<method>()`) or via grouped IDE-discoverable namespaces (`rw.<namespace>.<method>()`):

- **Connectivity & Capabilities**: `test_connection()`, `get_capabilities(probe_permissions=False)`, `close()`
- **Cluster (`rw.cluster.*`)**: `get_cluster_info()`, `get_cluster_metrics(hours=24, period=300)`, `get_cpu_utilization(hours=24)`, `get_storage_utilization()`, `get_connection_metrics()`, `get_serverless_metrics()`, `inspect_cluster(hours=24)`
- **Queries (`rw.queries.*`)**: `get_query_history(...)`, `get_slow_queries(hours=24, threshold_seconds=60)`, `get_failed_queries(hours=24)`, `get_running_queries()`, `get_query_details(query_id)`, `get_expensive_queries(hours=24, limit=20)`, `get_query_execution_stats(query_id, include_explain=False)`, `analyze_query(query_id, include_explain=False)`, `compare_query_template(sql_or_fingerprint, current_window="24h", baseline_window="7d")`
- **Tables (`rw.tables.*`)**: `list_tables(schema=None)`, `get_table_stats(schema=None)`, `get_table_size(schema, table)`, `get_table_distribution(schema, table)`, `get_table_sort_info(schema, table)`, `get_table_skew(schema, table)`, `get_table_columns(schema, table)`, `inspect_table(schema, table, depth="deep")`
- **Storage (`rw.storage.*`)**: `get_storage_summary()`, `get_largest_tables(limit=20)`, `get_table_growth(schema, table)`, `get_storage_trends(hours=168)`, `inspect_storage()`
- **Workload (`rw.workload.*`)**: `get_wlm_metrics(hours=24)`, `get_queue_statistics(hours=24)`, `get_workload_summary(hours=24)`, `analyze_workload(hours=24)`, `get_user_workload_breakdown(hours=24, limit=50)`
- **Sessions & Locks (`rw.sessions.*`)**: `get_active_sessions(limit=100)`, `get_locks(blocking_only=False, limit=100)`, `detect_blocking_chains(limit=200)`
- **Catalog Inventory (`rw.catalog.*`)**: `list_databases(limit=100)`, `list_schemas(database=None, limit=200)`, `get_external_tables(schema=None, limit=200)`
- **Diagnostics & Advisor (`rw.diagnostics.*`)**: `get_alert_events(hours=24, limit=100)`, `get_load_errors(hours=24, limit=50)`, `get_maintenance_plan(schema=None, limit=500)`
- **Intelligence & History**: `configure_rules({...})`, `register_rule(rule)`, `detect_anomalies(hours=24)`, `record_snapshot(hours=24)`, `compare_query_performance(query_id, current_window="24h", baseline_window="7d")`
- **Exporters**: `export_json(report, path)`, `export_parquet(records, path)`, `to_dataframe(records)`, `report.to_dict()`, `report.to_json()`, `report.to_dataframe()`
