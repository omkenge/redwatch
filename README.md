# Redwatch — Universal Redshift Observability Python SDK (v1.0)

**Deep Amazon Redshift observability through simple Python function calls.**

`Redwatch` is a pure Python SDK dedicated exclusively to **Amazon Redshift** (Provisioned clusters and Redshift Serverless workgroups). It provides structured metadata extraction, query diagnostics, table health inspection, WLM analysis, sessions/lock contention detection, deterministic rules, optional historical tracking, and explainable root-cause hypotheses—with no servers, dashboards, or deployment infrastructure required.

---

## Key Capabilities

- **Cluster Observability (`rw.cluster.*`)**: Cluster/workgroup metadata and CloudWatch metrics (`CPUUtilization`, `DatabaseConnections`, `PercentageDiskSpaceUsed`, `ReadIOPS`/`WriteIOPS`, `ComputeCapacity`, `QueriesRunning`, `QueriesQueued`).
- **Query Observability & Deep Analysis (`rw.queries.*`)**: Time-bounded extraction from `SYS_QUERY_HISTORY`, `SYS_QUERY_DETAIL`, `SYS_QUERY_TEXT`, `SVL_QUERY_SUMMARY`, and `STV_INFLIGHT` with scan, disk spill, queueing, optional `EXPLAIN`, and baseline regression analysis.
- **Table & Storage Observability (`rw.tables.*`, `rw.storage.*`)**: Physical metadata from `SVV_TABLE_INFO`, `SVV_TABLES`, `SVV_COLUMNS`, and `SVV_DISKUSAGE` (skew, unsorted %, `stats_off`, sort keys, storage growth).
- **Workload Management (`rw.workload.*`)**: Queue wait, execution time, service-class breakdown (`STL_WLM_QUERY` on Provisioned; `SYS_QUERY_HISTORY` breakdown on Serverless), and per-user resource rollups.
- **Sessions, Locks & Diagnostics (`rw.sessions.*`, `rw.diagnostics.*`, `rw.catalog.*`)**: Active sessions, relation lock trees & blocking chains (`SVV_TRANSACTIONS`), planner alert events (`STL_ALERT_EVENT_LOG`), COPY load errors (`STL_LOAD_ERRORS` / `SYS_LOAD_ERROR_DETAIL`), Spectrum external tables (`SVV_EXTERNAL_TABLES`), and read-only `VACUUM`/`ANALYZE` plans.
- **12 Deterministic Intelligence Rules**: `SLOW_QUERY`, `QUERY_REGRESSION`, `HIGH_SCAN_VOLUME`, `DISK_SPILL`, `TABLE_SKEW`, `TABLE_UNSORTED`, `STALE_STATISTICS`, `HIGH_CPU`, `STORAGE_PRESSURE`, `WORKLOAD_QUEUEING`, `TABLE_GROWTH_ANOMALY`, and `QUERY_FAILURE_SPIKE`—plus custom rule registration.
- **Optional Historical Persistence**: Works statelessly, or stores snapshots in-memory (`memory://`), SQLite (`sqlite:///redshift_history.db`), or PostgreSQL (`postgresql://...`).
- **Safety by Default**: Strict read-only SQL validation, explicit-column projections (no `SELECT *`), bounded queries, and automatic credential/SQL-literal masking.

---

## Installation

```bash
pip install Redwatch
# Optional extras:
pip install "Redwatch[direct]"   # Direct host/port psycopg connection
pip install "Redwatch[postgres]" # PostgreSQL history store
pip install "Redwatch[pandas]"   # report.to_dataframe()
pip install "Redwatch[parquet]"  # export_parquet()
```

Local development install:

```bash
pip install -e ".[dev]"
```

> **Note:** Install with `pip install Redwatch`, and always import the lowercase package in Python: `from redwatch import RedshiftWatch` (required on case-sensitive Linux/macOS environments).

---

## Quick Start

### 1. IAM / Redshift Data API (Recommended)

```python
from redwatch import RedshiftWatch

with RedshiftWatch(
    cluster_identifier="production-cluster",
    database="analytics",
    db_user="redwatch_monitor",
    region="ap-south-1",
    auth="iam",
) as rw:
    rw.test_connection()
    print(rw.cluster.info())
    print(rw.queries.slow(hours=24, threshold_seconds=60))
    report = rw.tables.inspect("public", "orders", depth="deep")
    print(report.summary, report.findings)
```

### 2. Redshift Serverless

```python
with RedshiftWatch(
    workgroup_name="analytics-wg",
    database="dev",
    region="ap-south-1",
    deployment_type="serverless",
    auth="iam",
) as rw:
    print(rw.get_serverless_metrics(hours=12))
    print(rw.analyze_workload(hours=24).to_json())
```

### 3. Direct Host / Password Connection (Read-Only)

```python
with RedshiftWatch(
    host="redshift-cluster.example.amazonaws.com",
    port=5439,
    database="dev",
    user="redwatch_monitor",
    password="...",
    read_only=True,
) as rw:
    rw.test_connection()
    print(rw.get_table_stats(schema="public"))
```

### 4. Optional Historical Tracking

```python
rw = RedshiftWatch(
    cluster_identifier="production-cluster",
    database="analytics",
    db_user="redwatch_monitor",
    region="ap-south-1",
    history_store="sqlite:///redshift_history.db",
)
rw.record_snapshot(hours=24)
cmp = rw.compare_query_performance(query_id=12345, current_window="24h", baseline_window="7d")
print(cmp.summary)
```

---

## Complete Developer Function Reference

Every capability can be called either as a flat method (`rw.<function>()`) or via IDE-friendly grouped namespaces (`rw.<namespace>.<method>()`).

### 1. Connectivity, Capabilities & SDK Discovery

| Function / Method | Usage Example | Meaning & When Developers Use It |
|---|---|---|
| `test_connection()` | `rw.test_connection()` | Runs a lightweight `SELECT 1` probe to confirm credentials, network access, and target reachability before running heavier telemetry calls. |
| `get_capabilities(probe_permissions=False)` | `rw.get_capabilities(probe_permissions=True)` | Returns `RedshiftCapabilities` showing which system views are supported on Provisioned vs Serverless (and optionally tests live `SELECT` permissions). |
| `close()` | `rw.close()` | Releases connection handles, cached state, and optional history store connections cleanly (also called automatically by `with RedshiftWatch(...) as rw:`). |
| `list_supported_modules()` | `from redwatch import list_supported_modules` | Returns the tuple of built-in observability modules (`cluster`, `queries`, `tables`, `storage`, `workload`, `sessions`, `catalog`, `diagnostics`, `intelligence`, `history`). |

---

### 2. Cluster Observability (`rw.cluster.*`)

| Flat Method | Namespace Shortcut | Usage Example | Meaning & When Developers Use It |
|---|---|---|---|
| `get_cluster_info()` | `rw.cluster.info()` | `rw.cluster.info()` | Fetches cluster/workgroup metadata (node type, node count, status, endpoint, encryption, or Serverless RPU limits) via AWS Redshift APIs. |
| `get_cluster_metrics(hours=24, period=300)` | `rw.cluster.metrics(hours=24)` | `rw.get_cluster_metrics(hours=24, period=300)` | Pulls CloudWatch infrastructure telemetry (CPU, disk %, connections, Read/Write IOPS & throughput, network, or Serverless RPU/concurrency) without fabricating unsupported metrics. |
| `get_cpu_utilization(hours=24, period=300)` | `rw.cluster.cpu(hours=24)` | `rw.cluster.cpu(hours=12)` | Returns CloudWatch `CPUUtilization` series (`latest`, `average`, `maximum`, datapoints) for Provisioned clusters. |
| `get_storage_utilization(hours=24, period=300)` | `rw.cluster.storage()` | `rw.get_storage_utilization()` | Returns CloudWatch `PercentageDiskSpaceUsed` series for Provisioned clusters to monitor disk headroom. |
| `get_connection_metrics(hours=24, period=300)` | `rw.cluster.connections()` | `rw.get_connection_metrics()` | Returns CloudWatch `DatabaseConnections` time series for both Provisioned clusters and Serverless workgroups. |
| `get_serverless_metrics(hours=24, period=300)` | `rw.cluster.serverless()` | `rw.get_serverless_metrics(hours=6)` | Returns Serverless `ComputeCapacity` (RPUs), active connections, running queries, and queued queries. |
| `inspect_cluster(hours=24, period=300)` | `rw.cluster.inspect()` | `rw.cluster.inspect(hours=24)` | One-call health audit evaluating cluster CPU/storage rules into a `ClusterInspectionResult` with `findings`, `health_score`, `root_causes`, and `recommendations`. |

---

### 3. Query Observability & Deep Analysis (`rw.queries.*`)

| Flat Method | Namespace Shortcut | Usage Example | Meaning & When Developers Use It |
|---|---|---|---|
| `get_query_history(...)` | `rw.queries.history(...)` | `rw.get_query_history(hours=24, status="completed", min_duration_seconds=10)` | Queries `SYS_QUERY_HISTORY` with time-bounded filters (`hours`, `limit`, `user_id`, `database`, `query_type`, `status`, `min_duration_seconds`) and redacted SQL text. |
| `get_slow_queries(hours=24, threshold_seconds=60.0, limit=50)` | `rw.queries.slow(...)` | `rw.queries.slow(hours=24, threshold_seconds=60)` | Finds queries whose execution duration exceeded `threshold_seconds` so engineers can target SLA bottlenecks first. |
| `get_failed_queries(hours=24, limit=50)` | `rw.queries.failed(hours=24)` | `rw.get_failed_queries(hours=24)` | Lists failed/cancelled queries (`failed` / `canceled`) along with error context for rapid incident triage. |
| `get_running_queries(limit=100)` | `rw.queries.running()` | `rw.get_running_queries()` | Inspects live in-flight queries (`STV_INFLIGHT` on Provisioned or running `SYS_QUERY_HISTORY` rows) to see what is running right now. |
| `get_expensive_queries(hours=24, limit=20)` | `rw.queries.expensive()` | `rw.get_expensive_queries(limit=20)` | Ranks queries by highest execution time, scanned bytes, and disk spill to pinpoint top compute consumers. |
| `get_query_details(query_id)` | `rw.queries.details(qid)` | `rw.get_query_details(12345)` | Extracts step/segment execution telemetry (`SYS_QUERY_DETAIL` / `SVL_QUERY_SUMMARY`) showing scan, join, sort, broadcast, and disk-spill steps. |
| `get_query_execution_stats(query_id, include_explain=False)` | `rw.queries.stats(qid)` | `rw.get_query_execution_stats(12345, include_explain=True)` | Aggregates query steps into `QueryExecutionStats` (`total_scanned_mb`, `total_spill_mb`, `has_disk_spill`, dominant step) and runs `EXPLAIN` only if explicitly requested. |
| `analyze_query(query_id, include_explain=False)` | `rw.queries.analyze(qid)` | `rw.analyze_query(12345)` | Deep one-call diagnostic producing `QueryAnalysisResult` explaining *why* a query was slow (scan volume, disk spill, queueing, historical regression, root causes, and concrete next steps). |
| `compare_query_performance(query_id, current_window="24h", baseline_window="7d")` | `rw.queries.compare(qid)` | `rw.compare_query_performance(12345, current_window="24h", baseline_window="7d")` | Compares average execution time in `current_window` against `baseline_window` using stored snapshots in `history_store` to flag `regressed=True/False`. |
| `compare_query_template(sql_or_fingerprint, current_window="24h", baseline_window="7d")` | `rw.queries.compare_template(sql)` | `rw.compare_query_template("SELECT * FROM public.orders WHERE id = 1")` | Groups repeated runs of the same normalized SQL template across different `query_id`s (ignoring literal/parameter differences) and detects runtime regressions. |

---

### 4. Table Observability & Deep Inspection (`rw.tables.*`)

| Flat Method | Namespace Shortcut | Usage Example | Meaning & When Developers Use It |
|---|---|---|---|
| `list_tables(schema=None, limit=500)` | `rw.tables.list(schema="public")` | `rw.list_tables(schema="public")` | Lists tables from `SVV_TABLES` (optionally filtered by schema) for catalog inventory. |
| `get_table_stats(schema=None, limit=500)` | `rw.tables.stats(schema="public")` | `rw.get_table_stats(schema="public")` | Extracts physical table health from `SVV_TABLE_INFO` (`size_mb`, `row_count`, `diststyle`, `sortkey1`, `unsorted_pct`, `stats_off_pct`, `skew_rows`). |
| `get_table_size(schema, table)` | `rw.tables.size("public", "orders")` | `rw.get_table_size("public", "orders")` | Fetches `TableInfo` metrics for a single table (returns `None` if not found). |
| `get_table_distribution(schema, table)` | `rw.tables.distribution("public", "orders")` | `rw.get_table_distribution("public", "orders")` | Returns a table's distribution style (`KEY`, `EVEN`, `ALL`, `AUTO`), skew ratio, and slice footprint summary. |
| `get_table_sort_info(schema, table)` | `rw.tables.sort_info("public", "orders")` | `rw.get_table_sort_info("public", "orders")` | Returns `TableSortInfo` (`sortkey1`, `unsorted_pct`, `stats_off_pct`, `vacuum_sort_benefit_pct`) to decide when `VACUUM`/`ANALYZE` is needed. |
| `get_table_skew(schema, table)` | `rw.tables.skew("public", "orders")` | `rw.get_table_skew("public", "orders")` | Queries `SVV_DISKUSAGE` per slice (Provisioned) to compute `slice_skew_ratio` (`max_slice_mb / min_slice_mb`) and identify hot compute slices. |
| `get_table_columns(schema, table)` | `rw.tables.columns("public", "orders")` | `rw.get_table_columns("public", "orders")` | Returns `TableColumnInfo` column types, nullability, encoding, and `sortkey` / `distkey` markers from `SVV_COLUMNS`. |
| `inspect_table(schema, table, depth="deep")` | `rw.tables.inspect("public", "orders")` | `rw.inspect_table("public", "orders", depth="deep")` | One-call table audit combining size, columns, slice skew, historical growth, findings (`TABLE_SKEW`, `TABLE_UNSORTED`, `STALE_STATISTICS`), health score, and remediation advice. |

---

### 5. Storage Observability (`rw.storage.*`)

| Flat Method | Namespace Shortcut | Usage Example | Meaning & When Developers Use It |
|---|---|---|---|
| `get_storage_summary(top_n_largest=20, limit=500)` | `rw.storage.summary()` | `rw.get_storage_summary()` | Aggregates total cluster GB, row counts, per-schema/per-database MB totals, and largest tables. |
| `get_largest_tables(limit=20)` | `rw.storage.largest(limit=20)` | `rw.get_largest_tables(limit=10)` | Lists the biggest tables by MB footprint to prioritize retention policies or compression review. |
| `get_table_growth(schema, table, hours=168)` | `rw.storage.growth("public", "orders")` | `rw.get_table_growth("public", "orders", hours=168)` | Returns recorded size/row snapshots over time for a table (requires configured `history_store`). |
| `get_storage_trends(hours=168)` | `rw.storage.trends(hours=168)` | `rw.get_storage_trends(hours=168)` | Returns historical cluster storage total snapshots over `hours` (requires configured `history_store`). |
| `inspect_storage(top_n_largest=20)` | `rw.storage.inspect()` | `rw.inspect_storage()` | Evaluates table growth anomalies against historical baselines and returns `StorageInspectionResult`. |

---

### 6. Workload Management & User Consumption (`rw.workload.*`)

| Flat Method | Namespace Shortcut | Usage Example | Meaning & When Developers Use It |
|---|---|---|---|
| `get_wlm_metrics(hours=24)` | `rw.workload.wlm_metrics(hours=24)` | `rw.get_wlm_metrics(hours=24)` | Extracts WLM queue stats (`STL_WLM_QUERY` service classes on Provisioned; `SYS_QUERY_HISTORY` query-type queues on Serverless). |
| `get_queue_statistics(hours=24)` | `rw.workload.queue_stats(hours=24)` | `rw.get_queue_statistics(hours=24)` | Alias for WLM queue metrics giving `avg_queue_seconds`, `max_queue_seconds`, `completed_count`, and `failed_count` per queue. |
| `get_workload_summary(hours=24)` | `rw.workload.summary(hours=24)` | `rw.get_workload_summary(hours=24)` | Summarizes total/running/queued/failed queries, `failure_rate_pct`, `avg_execution_seconds`, and `p95_execution_seconds`. |
| `analyze_workload(hours=24)` | `rw.workload.analyze(hours=24)` | `rw.analyze_workload(hours=24)` | Correlates queueing delays, failure spikes, and cluster CPU metrics to diagnose concurrency contention (`WorkloadAnalysisResult`). |
| `get_user_workload_breakdown(hours=24, limit=50)` | `rw.workload.by_user(hours=24)` | `rw.workload.by_user(hours=24, limit=10)` | Aggregates query count, failed count, max/avg runtime, scanned MB, and spill MB grouped by `user_id` and `database_name`. |

---

### 7. Active Sessions, Locks & Blocking Chains (`rw.sessions.*`)

| Flat Method | Namespace Shortcut | Usage Example | Meaning & When Developers Use It |
|---|---|---|---|
| `get_active_sessions(limit=100)` | `rw.sessions.active()` | `rw.sessions.active(limit=50)` | Lists active sessions from `STV_SESSIONS` (Provisioned) or `SYS_SESSION_HISTORY` (Serverless) with user, database, start time, and client host. |
| `get_locks(blocking_only=False, limit=100)` | `rw.sessions.locks(blocking_only=True)` | `rw.get_locks(blocking_only=True)` | Reads `SVV_TRANSACTIONS` joined with `PG_CLASS`/`PG_NAMESPACE` to show lock modes and ungranted/waiting locks (Provisioned only). |
| `detect_blocking_chains(limit=200)` | `rw.sessions.blocking_chains()` | `rw.sessions.blocking_chains()` | Correlates waiting locks with lock holders on the same relation into `BlockingAnalysisResult` (`waiter_pid -> blocker_pid`, table, lock mode, `BLOCKING_LOCK` finding). |

---

### 8. Redshift Catalog & Spectrum Inventory (`rw.catalog.*`)

| Flat Method | Namespace Shortcut | Usage Example | Meaning & When Developers Use It |
|---|---|---|---|
| `list_databases(limit=100)` | `rw.catalog.databases()` | `rw.catalog.databases()` | Lists local/shared Redshift databases and owners from `SVV_DATABASES`. |
| `list_schemas(database=None, limit=200)` | `rw.catalog.schemas(database="analytics")` | `rw.list_schemas(database="analytics")` | Lists schemas and owners from `SVV_SCHEMATA`, optionally filtered by database. |
| `get_external_tables(schema=None, limit=200)` | `rw.catalog.external_tables()` | `rw.catalog.external_tables(schema="spectrum_ext")` | Lists Redshift Spectrum external tables (`SVV_EXTERNAL_TABLES`) with S3 `location`, input format, and serde metadata. |

---

### 9. Diagnostics, Maintenance Advisor, Intelligence Rules & History (`rw.diagnostics.*`)

| Flat Method | Namespace Shortcut | Usage Example | Meaning & When Developers Use It |
|---|---|---|---|
| `get_alert_events(hours=24, limit=100)` | `rw.diagnostics.alerts(hours=24)` | `rw.diagnostics.alerts(hours=24)` | Extracts planner/execution alerts from `STL_ALERT_EVENT_LOG` (missing statistics, nested loops, selective filter, ghost rows) on Provisioned clusters. |
| `get_load_errors(hours=24, limit=50)` | `rw.diagnostics.load_errors(hours=24)` | `rw.diagnostics.load_errors(hours=24)` | Fetches Redshift `COPY` failure details (`filename`, `line_number`, `colname`, `err_code`, `err_reason`) from `STL_LOAD_ERRORS` or Serverless `SYS_LOAD_ERROR_DETAIL`. |
| `get_maintenance_plan(schema=None, limit=500)` | `rw.diagnostics.maintenance_plan()` / `rw.tables.maintenance_plan()` | `rw.diagnostics.maintenance_plan(schema="public")` | Synthesizes a prioritized, **read-only** `VACUUM`, `ANALYZE`, and `DISTKEY_REVIEW` recommendation plan from observed table health metrics (never executes DDL). |
| `configure_rules(overrides)` | `rw.diagnostics.configure_rules(...)` | `rw.configure_rules({"slow_query": {"threshold_seconds": 120}})` | Customizes thresholds or enables/disables any of the 12 built-in anomaly rules at runtime. |
| `register_rule(rule, overwrite=True)` | `rw.diagnostics.register_rule(rule)` | `rw.register_rule(MyCustomRule())` | Registers a developer-defined rule implementing the `Rule` protocol into the SDK intelligence engine. |
| `detect_anomalies(hours=24)` | `rw.diagnostics.anomalies(hours=24)` | `rw.detect_anomalies(hours=24)` | Runs bounded concurrent collection across queries, tables, workload, and cluster CloudWatch metrics, evaluates all rules, computes `HealthScore`, and correlates root causes. |
| `record_snapshot(hours=24)` | `rw.diagnostics.record_snapshot(hours=24)` | `rw.record_snapshot(hours=24)` | Persists current query runs, table sizes, storage totals, workload summary, and detected findings into `history_store` for future baseline comparison. |

---

### 10. Report Methods & Data Exporters

| Function / Method | Usage Example | Meaning & When Developers Use It |
|---|---|---|
| `report.to_dict()` | `report.to_dict()` | Serializes any structured SDK report (`BaseReport` subclass or `QueryComparisonResult`) into a plain JSON-safe Python `dict`. |
| `report.to_json(indent=2)` | `report.to_json()` | Serializes any report directly to a formatted JSON string for logging, tickets, or downstream storage. |
| `report.to_dataframe()` | `report.to_dataframe()` | Converts `report.findings` into a `pandas.DataFrame` (requires optional `Redwatch[pandas]`). |
| `export_json(data, path=None)` | `export_json(report, path="report.json")` | Top-level exporter returning JSON text and optionally writing it to `path` for reports, models, or lists. |
| `export_parquet(records, path=None)` | `export_parquet(report.findings, path="findings.parquet")` | Top-level Snappy-compressed Apache Parquet exporter using `pyarrow` (`Redwatch[parquet]`). |
| `to_dataframe(records)` | `to_dataframe(queries)` | Converts any list of Pydantic models (e.g., `QueryRecord`, `TableInfo`, `Finding`) to a `pandas.DataFrame` (`Redwatch[pandas]`). |
| `findings_to_dataframe(findings)` | `findings_to_dataframe(report.findings)` | Converts `Finding` lists cleanly to a tabular `pandas.DataFrame` even when empty. |

---

## Built-in Intelligence Rules (12 Rules)

Every rule can be tuned via `rw.configure_rules({...})` and emits evidence-backed `Finding` objects:

1. `SLOW_QUERY` — Query execution duration exceeds configured threshold (`60s` default)
2. `QUERY_REGRESSION` — Query duration regressed vs historical baseline (`1.5x` default)
3. `HIGH_SCAN_VOLUME` — Total query scanned bytes exceeds threshold (`5120 MB` default)
4. `DISK_SPILL` — Query spilled intermediate blocks to disk (`100 MB` default)
5. `TABLE_SKEW` — Uneven row distribution across Redshift slices (`4.0x` default)
6. `TABLE_UNSORTED` — High unsorted row percentage requiring `VACUUM` (`20%` default)
7. `STALE_STATISTICS` — Outdated table statistics (`stats_off >= 10%` default)
8. `HIGH_CPU` — Elevated cluster CPU utilization (`85%` default)
9. `STORAGE_PRESSURE` — High cluster disk utilization (`85%` default)
10. `WORKLOAD_QUEUEING` — Elevated average WLM/query queue wait (`10s` default)
11. `TABLE_GROWTH_ANOMALY` — Unusual table growth vs previous snapshot (`25%` default)
12. `QUERY_FAILURE_SPIKE` — Elevated workload query failure rate (`10%` default)

---

## Documentation

- [Folder Structure & Quick Feature Locator](docs/folder-structure.md)
- [Installation Guide](docs/installation.md)
- [Authentication Guide](docs/authentication.md)
- [API Reference](docs/api-reference.md)
- [System Views, Permissions & Compatibility](docs/system-views-and-permissions.md)
- [Architecture & Performance Considerations](docs/architecture.md)
- [Troubleshooting Guide](docs/troubleshooting.md)
- [Runnable Examples](examples/README.md)
- [Changelog](CHANGELOG.md) | [Contributing](CONTRIBUTING.md) | [Security](SECURITY.md)
