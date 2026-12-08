# Changelog

All notable changes to **RedWatch** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-08

### Added
- Shared monitoring engine (`MonitoringEngine`) with Pydantic v2 configuration and data contracts.
- Redshift Provisioned and Serverless Data API connectors with throttling backoff, polling, and pagination.
- Six collector plugins: `storage`, `query_performance`, `query_resource`, `cluster_health`, `workload`, `table_health`.
- Processing engine for normalization, unit conversion, deduplication, percentiles, storage growth, and threshold violations.
- Independent exporters for Amazon CloudWatch Metrics & Logs, Amazon S3 Parquet, and Prometheus.
- `RedWatch-Redshift-360` CloudWatch dashboard builder (with disabled-collector placeholders) and Grafana dashboard JSON.
- CloudWatch Alarms + SNS alerting framework.
- Modular CloudFormation templates (`main.yaml` + nested `iam`, `lambda`, `eventbridge`, `cloudwatch`, `s3`, `alarms`), Terraform module, Docker/Compose setup, and Typer CLI (`init`, `configure`, `validate`, `deploy`, `status`, `dashboard`, `upgrade`, `uninstall`, `run`).
- Optional AWS Glue 4.0 + Apache Iceberg starter integration (`redwatch-glue-iceberg-1.0.0.zip`).
- Automated release packaging script (`scripts/build_release.py`) with SHA-256 checksums and GitHub Actions CI/CD workflows.
