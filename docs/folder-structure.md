# Folder Structure & Quick Feature Locator

Use this map to jump directly from a Redshift observability question to the right SDK namespace, flat method, collector module, SQL builder, or runnable example.

## Repository Layout

```text
redwatch/
├── src/redwatch/
│   ├── __init__.py              # Public package exports (RedshiftWatch, models, exceptions)
│   ├── client.py                # RedshiftWatch class (flat methods + rw.<domain> namespaces)
│   ├── namespaces.py            # IDE-friendly rw.cluster / queries / tables / sessions / ...
│   ├── config.py                # RedwatchConfig, RetryConfig, RuleThresholdConfig
│   ├── exceptions.py            # RedwatchError hierarchy
│   ├── redaction.py             # Secret & SQL-literal masking utilities
│   ├── core/                    # Models, unified BaseReport results, capability probing, connection
│   ├── sql/                     # Read-only, time-bounded SQL builders & guardrails
│   ├── collectors/              # Raw telemetry collectors (cluster, queries, tables, storage, workload, sessions, diagnostics)
│   ├── analysis/                # Multi-signal analyzers & deterministic root-cause correlation
│   ├── intelligence/            # Rules engine (12+ rules), scoring & recommendation extractors
│   ├── history/                 # Optional memory://, sqlite:///, and postgresql:// history stores
│   └── exporters/               # JSON, optional Pandas DataFrame, and Snappy Parquet exporters
├── examples/
│   ├── README.md                # Index of all SDK examples by task
│   ├── *.py                     # Core 11 single-file examples
│   └── advanced/                # Locks/sessions, alert/load-error diagnostics, catalog & user rollups
├── docs/                        # Installation, Auth, API Reference, System Views, Architecture, Troubleshooting
└── tests/
    ├── unit/                    # Fast offline unit tests with mocked Redshift Data API & CloudWatch
    └── integration/             # Live Amazon Redshift test template
```

## Quick Feature Locator

| What do you want to inspect? | Namespace shortcut (`rw.<domain>.`) | Flat method on `rw` | Source Module |
|---|---|---|---|
| Cluster / Workgroup health & CPU | `rw.cluster.info()`, `rw.cluster.metrics()`, `rw.cluster.inspect()` | `rw.get_cluster_info()`, `rw.get_cluster_metrics()` | `collectors/cluster.py` |
| Slow / failed / running queries | `rw.queries.slow()`, `rw.queries.failed()`, `rw.queries.analyze()` | `rw.get_slow_queries()`, `rw.analyze_query()` | `collectors/queries.py` |
| Query regression vs baseline | `rw.queries.compare(qid)` | `rw.compare_query_performance(qid)` | `history/` + `client.py` |
| Active sessions, locks & blockers | `rw.sessions.active()`, `rw.sessions.locks()`, `rw.sessions.blocking_chains()` | `rw.get_active_sessions()`, `rw.detect_blocking_chains()` | `collectors/sessions.py` |
| Per-user & DB resource usage | `rw.workload.by_user()` | `rw.get_user_workload_breakdown()` | `collectors/sessions.py` |
| WLM queues & concurrency | `rw.workload.wlm_metrics()`, `rw.workload.analyze()` | `rw.get_wlm_metrics()`, `rw.analyze_workload()` | `collectors/workload.py` |
| Table skew, sort & health | `rw.tables.skew()`, `rw.tables.inspect()` | `rw.get_table_skew()`, `rw.inspect_table()` | `collectors/tables.py` |
| Read-only VACUUM/ANALYZE plan | `rw.tables.maintenance_plan()`, `rw.diagnostics.maintenance_plan()` | `rw.get_maintenance_plan()` | `collectors/diagnostics.py` |
| Planner alerts (`STL_ALERT_EVENT_LOG`) | `rw.diagnostics.alerts()` | `rw.get_alert_events()` | `collectors/diagnostics.py` |
| COPY load errors | `rw.diagnostics.load_errors()` | `rw.get_load_errors()` | `collectors/diagnostics.py` |
| DBs, schemas & Spectrum tables | `rw.catalog.databases()`, `rw.catalog.schemas()`, `rw.catalog.external_tables()` | `rw.list_databases()`, `rw.get_external_tables()` | `collectors/diagnostics.py` |
| Storage summary & growth | `rw.storage.summary()`, `rw.storage.growth()`, `rw.storage.inspect()` | `rw.get_storage_summary()`, `rw.inspect_storage()` | `collectors/storage.py` |
| Anomalies & custom rules | `rw.diagnostics.anomalies()`, `rw.diagnostics.register_rule()` | `rw.detect_anomalies()`, `rw.register_rule()` | `intelligence/rules.py` |
