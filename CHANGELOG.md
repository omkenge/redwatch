# Changelog

## 1.0.0 — 2026-12-08

- Initial release of the `Redwatch` Universal Redshift Observability Python SDK.
- Added `RedshiftWatch` client supporting Provisioned clusters and Redshift Serverless via Redshift Data API, IAM, STS AssumeRole, AWS Profiles, Secrets Manager, and optional direct `psycopg` connections.
- Added Cluster, Query, Table, Storage, and Workload collectors with deployment-aware capability detection.
- Added deep query, table, workload, and deterministic root-cause correlation analyzers.
- Added 12 configurable intelligence rules plus custom rule registration and explainable health scores.
- Added optional `InMemoryHistoryStore`, `SQLiteHistoryStore`, `PostgresHistoryStore`, JSON/DataFrame/Parquet exporters, runnable examples, documentation, and mocked unit tests.
