# RedWatch — Amazon Redshift Observability Platform

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12+-blue.svg)](pyproject.toml)

**RedWatch** is an open-source, cloud-native monitoring, observability, and performance analytics platform for **Amazon Redshift** (both **Provisioned** clusters and **Serverless** workgroups).

Organizations can deploy RedWatch into their own AWS accounts via **CLI**, **AWS CloudFormation**, **S3 release bundle**, **Terraform**, or **Docker**, with every deployment mode powered by **one shared monitoring engine**.

---

## Architecture

```mermaid
flowchart LR
    CLI["CLI / Docker / EventBridge Lambda"] --> Engine["Shared MonitoringEngine"]
    Engine --> Collectors["6 Collector Plugins<br/>(Storage, QueryPerf, QueryResource, ClusterHealth, Workload, TableHealth)"]
    Collectors --> Connector["Redshift Data API + CloudWatch Reader"]
    Engine --> Processor["Processing Engine<br/>(Normalize, Percentiles, Growth, Thresholds)"]
    Processor --> CW["CloudWatch Metrics + Logs Insights<br/>(RedWatch-Redshift-360 Dashboard)"]
    Processor --> S3["S3 Partitioned Parquet<br/>(Optional Historical Analytics)"]
    Processor --> Prom["Prometheus Endpoint<br/>(Optional Self-Hosted / Grafana)"]
```

See [docs/architecture.md](docs/architecture.md) and ADRs in `docs/adr/` for full design details.

---

## Key Features

- **Unified Redshift Support**: Works with both **Redshift Provisioned** and **Redshift Serverless** via the AWS Redshift Data API (`SYS_QUERY_HISTORY`, `SYS_QUERY_DETAIL`, `SYS_SESSION_HISTORY`, `SVV_TABLE_INFO`) plus AWS-vended CloudWatch metrics.
- **6 Modular Collector Plugins**:
  - `storage`: Total, database, schema, and top-N table storage, row counts, and storage growth.
  - `query_performance`: Top 30 slowest queries, execution/queue durations, returned rows/bytes, redacted SQL text.
  - `query_resource`: Scan volume, local/remote disk spill MB, read/write blocks.
  - `cluster_health`: CPU / Serverless RPU utilization, storage %, DB connections, active sessions.
  - `workload`: Active, queued, completed, failed, cancelled queries, throughput, failure rate.
  - `table_health`: Unsorted %, stale statistics (`stats_off`), row skew, vacuum/analyze candidates.
- **Cost-Conscious Cardinality Controls**: Low-cardinality aggregates (`avg`, `p50`, `p95`, `max`) go to CloudWatch Metrics; high-cardinality per-query and per-table records go to CloudWatch Logs Insights and optional S3 Parquet.
- **RedWatch-Redshift-360 Dashboard & Alarms**: 12-section CloudWatch dashboard (with explicit unavailable notices when a collector is disabled), optional Grafana JSON, and configurable CloudWatch Alarms + SNS alerts.
- **Secure by Default**: Read-only SQL guardrails, query-text & credential redaction, least-privilege IAM policies, encrypted S3 buckets with public access blocked, and zero hardcoded credentials.
- **Optional AWS Glue & Apache Iceberg Integration**: Independently packaged starter bundle (`redwatch-glue-iceberg-<version>.zip`) demonstrating Glue 4.0 native Iceberg tables (`--datalake-formats iceberg`).

---

## Quick Start (CLI)

```bash
pip install redwatch

# 1. Generate configuration interactively (or pass --non-interactive flags)
redwatch init

# 2. Validate config, AWS credentials, IAM permissions, and Redshift connectivity
redwatch validate

# 3. Deploy CloudFormation stack, Lambda collector, EventBridge schedule, dashboard & alarms
redwatch deploy

# 4. Inspect status or open the CloudWatch dashboard
redwatch status
redwatch dashboard
```

---

## Installation Methods

| Method | Best For | Documentation |
|---|---|---|
| **Python CLI (`pip install redwatch`)** | Fast interactive setup & stack management | [docs/cli.md](docs/cli.md) |
| **AWS CloudFormation** | Native AWS IaC / enterprise review | [docs/cloudformation.md](docs/cloudformation.md) |
| **S3 Release Bundle (`redwatch-aws-1.0.0.zip`)** | Air-gapped / GitHub Releases artifact upload | [docs/s3-deployment.md](docs/s3-deployment.md) |
| **Docker / Compose** | Self-hosted containers & Prometheus/Grafana | [docs/docker.md](docs/docker.md) |
| **Terraform** | Multi-cloud / Terraform pipelines | [docs/terraform.md](docs/terraform.md) |

---

## Example Configuration (`redwatch.yaml`)

See [redwatch.example.yaml](redwatch.example.yaml) for the full annotated configuration.

```yaml
version: "1.0"
project:
  name: redwatch
  environment: production
aws:
  region: ap-south-1
redshift:
  type: provisioned
  cluster_identifier: analytics-cluster
  database: dev
  authentication: iam
  db_user: redwatch_monitor
```

---

## Security & Read-Only Guarantee

- Monitoring queries are validated read-only (`SELECT` only — `DROP`, `DELETE`, `CANCEL`, `VACUUM`, etc. are blocked in code).
- Query literals and embedded `CREDENTIALS` clauses are redacted before logging or exporting.
- Separate deployment ([deployment-policy.json](infrastructure/policies/deployment-policy.json)) and runtime ([runtime-policy.json](infrastructure/policies/runtime-policy.json)) IAM policies are documented in [docs/security.md](docs/security.md).

---

## Known Limitations

- Redshift Data API enforces a 100 MB per-statement result size limit and requires IAM or Secrets Manager permissions.
- `SVV_TABLE_INFO` requires superuser or explicit `SELECT` grant in Redshift and omits empty (0-row) tables.
- Live AWS integration tests require an actual AWS account and Redshift target and were not executed in the offline build environment (all unit tests and CloudFormation lint checks ran locally).

---

## Contributing & License

- Contributions welcome! Read [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- Security disclosures: see [SECURITY.md](SECURITY.md).
- Licensed under the [Apache License 2.0](LICENSE).
