# ADR-0003: Metric Cardinality, CloudWatch Costs & S3 Parquet

- **Status**: Accepted
- **Date**: 2026-12-08

## Context

Publishing per-query IDs, full SQL strings, or thousands of table names as CloudWatch custom metric dimensions causes unbounded metric cardinality and high monthly AWS CloudWatch bills.

## Decision

1. Distinguish `record_type == "metric"` (low cardinality) from `record_type == "detail"` (high cardinality) in `MetricRecord`.
2. `CloudWatchExporter` only publishes `record_type == "metric"` records using bounded dimensions (`ClusterId`, `Environment`, `Database`, `Collector`, and `Schema` capped by `max_schema_dimensions`) plus aggregated statistics (`avg`, `p50`, `p95`, `p99`, `max`, `sum`, `count`) computed by `ProcessingEngine`.
3. Detailed records (Top 30 slowest queries, per-table health/storage rows, disk spill per query) are exported to **CloudWatch Logs** (JSON structured logs queried by CloudWatch Logs Insights on the dashboard) and optionally to **Amazon S3 as Parquet** partitioned by `account_id/region/cluster_id/year/month/day/collector/data.parquet`.

## Consequences

- **Positive**: Predictable, low CloudWatch custom-metric cost even on clusters with thousands of tables and millions of queries; full historical analytical fidelity in S3 Parquet.
- **Negative**: Detailed historical query drill-downs require either CloudWatch Logs Insights or S3 Parquet (Athena/Redshift Spectrum/DuckDB).
