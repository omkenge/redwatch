# Exporters Reference

RedWatch decouples metric collection and processing from export sinks via `BaseExporter` and `ExporterRegistry`. If one exporter fails, RedWatch isolates the failure and executes all remaining exporters.

## 1. CloudWatchExporter (`exporters.cloudwatch`)
- **Metrics**: Publishes only `RecordType.METRIC` records to `PutMetricData` using bounded dimensions (`ClusterId`, `Environment`, `Database`, `Collector`, and capped `Schema`).
- **Logs**: Publishes `RecordType.DETAIL` records (e.g., Top 30 slowest queries, per-table metrics) and `ThresholdViolation` events as structured JSON to CloudWatch Logs for Logs Insights queries.

## 2. S3Exporter (`exporters.s3`)
- **Format**: Snappy-compressed Apache Parquet (`pyarrow`).
- **Partition Layout**:
  `s3://<bucket>/<prefix?>/<account_id>/<region>/<cluster_id>/<year>/<month>/<day>/<collector>/data_<HHMMSS>_<correlation_id>.parquet`
- **Encryption**: SSE-S3 (`AES256`) by default, or `aws:kms` when `kms_key_id` is set.

## 3. PrometheusExporter (`exporters.prometheus`)
- Exposes low-cardinality `RecordType.METRIC` values as Prometheus gauges (`<metric_prefix>_<metric_name>`) with labels `cluster_id`, `environment`, `database`, `collector`, `schema`.
- Starts an HTTP `/metrics` server on `bind_address:port` when running `redwatch run` (e.g. Docker mode).
