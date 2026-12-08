# Cost Optimization Guide

RedWatch is engineered to keep AWS observability costs predictable on large Redshift estates:

1. **Bounded CloudWatch Custom Metric Cardinality**:
   - Individual queries (`QueryId`), SQL text, and thousands of table names are **never** emitted as CloudWatch custom metric dimensions.
   - Instead, `ProcessingEngine` computes low-cardinality aggregates (`avg`, `p50`, `p95`, `max`, `sum`, `count`) for CloudWatch Metrics, while detailed records go to CloudWatch Logs Insights and optional S3 Parquet.
   - `schema_storage_gb` dimensions are capped via `collectors.storage.max_schema_dimensions` (default `50`) and `exporters.cloudwatch.max_schema_dimensions`.
2. **Configurable Collection Intervals**:
   - Heavy metadata collectors (`storage`, `table_health`) default to `3600s` (hourly).
   - Lightweight health/workload collectors (`cluster_health`, `workload`) default to `300s`.
   - Disable unused collectors cleanly to eliminate unnecessary Redshift Data API calls and CloudWatch metrics.
3. **S3 Parquet Lifecycle**:
   - Historical S3 exports use Snappy-compressed Parquet and S3 Lifecycle expiration (`retention_days`, default `90`).
4. **Log Retention**:
   - CloudWatch Log Groups enforce `RetentionInDays` (default `90` for detail logs, `30` for Lambda logs) so log storage does not grow unbounded.
