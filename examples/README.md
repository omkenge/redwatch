# Redwatch Examples Directory

Quick index of runnable SDK examples organized by use case.

## 1. Quickstart & Cluster Infrastructure
- [`basic_connection.py`](basic_connection.py) — IAM / Data API and read-only connectivity check
- [`cluster_monitoring.py`](cluster_monitoring.py) — Cluster info, CloudWatch CPU/IOPS/connections, and `inspect_cluster()`

## 2. Queries, Performance & Workload
- [`query_monitoring.py`](query_monitoring.py) — Query history filtering, failed/running queries, step details
- [`slow_query_analysis.py`](slow_query_analysis.py) — Deep `analyze_query()` diagnostics & EXPLAIN inspection
- [`workload_analysis.py`](workload_analysis.py) — WLM queues, Serverless breakdown, and contention analysis
- [`advanced/catalog_and_user_workload.py`](advanced/catalog_and_user_workload.py) — Databases, schemas, Spectrum external tables (`SVV_EXTERNAL_TABLES`), and per-user query resource breakdown

## 3. Tables, Storage & Maintenance
- [`table_health.py`](table_health.py) — Deep table inspection (skew, unsorted %, stale stats, columns)
- [`storage_analysis.py`](storage_analysis.py) — Largest tables, schema/database storage distribution
- [`advanced/alerts_and_load_errors.py`](advanced/alerts_and_load_errors.py) — Planner alerts (`STL_ALERT_EVENT_LOG`), COPY load errors, and read-only VACUUM/ANALYZE maintenance plans

## 4. Sessions & Locking Diagnostics
- [`advanced/locks_and_sessions.py`](advanced/locks_and_sessions.py) — Active sessions, relation locks (`SVV_TRANSACTIONS`), and blocking-chain detection

## 5. Rules, History & Exports
- [`anomaly_detection.py`](anomaly_detection.py) — One-call `detect_anomalies()` + health score + root-cause correlation
- [`historical_comparison.py`](historical_comparison.py) — SQLite snapshots and query baseline regression comparison
- [`custom_rule.py`](custom_rule.py) — Custom rule registration via `register_rule()` and threshold tuning
- [`custom_export.py`](custom_export.py) — JSON, Snappy Parquet, and optional Pandas DataFrame exports
