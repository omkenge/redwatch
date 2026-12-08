# Redwatch — Universal Redshift Observability Python SDK (v1.0)

**Deep Amazon Redshift observability through simple Python function calls.**

`Redwatch` is a pure Python SDK dedicated exclusively to **Amazon Redshift** (Provisioned clusters and Redshift Serverless workgroups). It provides structured metadata extraction, query diagnostics, table health inspection, WLM analysis, deterministic rules, optional historical tracking, and explainable root-cause hypotheses—with no servers, dashboards, or deployment infrastructure required.

---

## Key Capabilities

- **Cluster Observability**: Cluster/workgroup metadata and CloudWatch metrics (`CPUUtilization`, `DatabaseConnections`, `PercentageDiskSpaceUsed`, `ReadIOPS`/`WriteIOPS`, `ComputeCapacity`, `QueriesRunning`, `QueriesQueued`).
- **Query Observability & Deep Analysis**: Time-bounded extraction from `SYS_QUERY_HISTORY`, `SYS_QUERY_DETAIL`, `SYS_QUERY_TEXT`, `SVL_QUERY_SUMMARY`, `STV_INFLIGHT` with scan, disk spill, queueing, optional `EXPLAIN`, and baseline regression analysis.
- **Table & Storage Observability**: Physical metadata from `SVV_TABLE_INFO`, `SVV_TABLES`, `SVV_COLUMNS`, and `SVV_DISKUSAGE` (skew, unsorted %, `stats_off`, sort keys, storage growth).
- **Workload Management (WLM)**: Queue wait, execution time, service-class breakdown (`STL_WLM_QUERY` on Provisioned; `SYS_QUERY_HISTORY` breakdown on Serverless).
- **12 Deterministic Intelligence Rules**: `SLOW_QUERY`, `QUERY_REGRESSION`, `HIGH_SCAN_VOLUME`, `DISK_SPILL`, `TABLE_SKEW`, `TABLE_UNSORTED`, `STALE_STATISTICS`, `HIGH_CPU`, `STORAGE_PRESSURE`, `WORKLOAD_QUEUEING`, `TABLE_GROWTH_ANOMALY`, and `QUERY_FAILURE_SPIKE`—plus custom rule registration.
- **Sessions, Locks & Diagnostics**: Active sessions, relation lock trees & blocking chains (`SVV_TRANSACTIONS`), planner alert events (`STL_ALERT_EVENT_LOG`), COPY load errors (`STL_LOAD_ERRORS` / `SYS_LOAD_ERROR_DETAIL`), Spectrum external tables (`SVV_EXTERNAL_TABLES`), per-user resource rollups, and read-only `VACUUM`/`ANALYZE` plans.
- **Domain Namespaces**: Discover features quickly via `rw.cluster`, `rw.queries`, `rw.tables`, `rw.storage`, `rw.workload`, `rw.sessions`, `rw.catalog`, and `rw.diagnostics`.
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

---

## Quick Start

### IAM / Redshift Data API (Recommended)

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
    print(rw.get_cluster_info())
    print(rw.get_slow_queries(hours=24, threshold_seconds=60))
    report = rw.inspect_table("public", "orders", depth="deep")
    print(report.summary, report.findings)
```

### Redshift Serverless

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

### Direct Host / Password Connection (Read-Only)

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

### Optional Historical Tracking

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
