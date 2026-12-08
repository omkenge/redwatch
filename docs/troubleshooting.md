# Troubleshooting Guide

- **`UnsupportedCapabilityError`**: Raised when calling Provisioned-only APIs (`get_cpu_utilization`, `get_storage_utilization`, `get_wlm_metrics`) on Serverless, or `get_serverless_metrics()` on Provisioned. Check `rw.get_capabilities(probe_permissions=True)`.
- **`PermissionError` on `svv_table_info`**: Ensure `GRANT ROLE sys:monitor TO redwatch_monitor;` and `GRANT SELECT ON svv_table_info TO redwatch_monitor;` were run in Redshift.
- **`HistoryStoreError` on `get_table_growth()` / `compare_query_performance()`**: Pass `history_store="sqlite:///redshift_history.db"` (or `"memory://"`) when creating `RedshiftWatch` and call `rw.record_snapshot()`.
- **`OptionalDependencyError`**: Install extras for optional features (`Redwatch[direct]`, `Redwatch[postgres]`, `Redwatch[pandas]`, `Redwatch[parquet]`).
