# RedWatch Architecture

## 1. Overview

**RedWatch** is a modular, cloud-native observability and performance analytics platform for Amazon Redshift (both Provisioned and Serverless).

Its core architectural rule is **One Shared Monitoring Engine, Multiple Deployment Methods**: CLI, AWS Lambda (via CloudFormation or Terraform), S3 release bundles, and Docker containers all execute the exact same Python package (`redwatch`), configuration schema, collectors, processing pipeline, and exporters.

```mermaid
flowchart TB
    subgraph Triggers["Execution & Deployment Triggers"]
        CLI["Typer CLI<br/>(redwatch run / deploy)"]
        EB["Amazon EventBridge Scheduler"]
        Docker["Docker / Self-Hosted Runner"]
    end

    subgraph App["Shared Monitoring Engine (redwatch.core.engine)"]
        Config["Configuration Layer<br/>(YAML + Env Overrides + Pydantic)"]
        Engine["MonitoringEngine<br/>(Orchestration & Partial-Failure Isolation)"]
        Proc["Processing Engine<br/>(Normalize, Aggregate, Growth, Thresholds)"]
    end

    subgraph Collectors["Collector Plugin Layer (CollectorRegistry)"]
        C1["StorageCollector"]
        C2["QueryPerformanceCollector"]
        C3["QueryResourceCollector"]
        C4["ClusterHealthCollector"]
        C5["WorkloadCollector"]
        C6["TableHealthCollector"]
    end

    subgraph Connectors["Connector Layer (Adapter + Capability Registry)"]
        Prov["ProvisionedRedshiftConnector<br/>(Redshift Data API)"]
        Serv["ServerlessRedshiftConnector<br/>(Redshift Data API)"]
        CWRead["CloudWatchMetricsReader"]
        SQL["SQL Loader & Capability Registry<br/>(SYS / SVV / STL)"]
    end

    subgraph Exporters["Exporter Layer (ExporterRegistry)"]
        ECW["CloudWatchExporter<br/>(Low-Cardinality Metrics + Logs Insights)"]
        ES3["S3Exporter<br/>(Partitioned Parquet History)"]
        EProm["PrometheusExporter<br/>(Exposition / HTTP Scrape)"]
    end

    CLI --> Engine
    EB -->|"AWS Lambda Handler"| Engine
    Docker --> Engine

    Config --> Engine
    Engine --> Collectors
    Collectors --> Connectors
    Connectors --> SQL
    Engine --> Proc
    Proc --> Exporters
```

---

## 2. Clean Architecture & Layer Responsibilities

Dependencies strictly point inward toward `redwatch.core` and `redwatch.config`. Infrastructure clients (`boto3`, `pyarrow`, `prometheus_client`) are injected at the composition root (CLI or Lambda handler).

| Layer | Package | Responsibility | Depends On |
|---|---|---|---|
| **Presentation / CLI** | `redwatch.cli` | Interactive setup, resource discovery, config validation, CloudFormation deployment, status, dashboard URL, upgrade, uninstall | `core`, `config`, `connectors`, `dashboard`, `alerts`, `utils` |
| **Configuration** | `redwatch.config` | Versioned YAML loading, `REDWATCH_*` env var overrides, Pydantic validation, schema migration | `utils` |
| **Core / Orchestration** | `redwatch.core` | Standard data contracts (`MetricRecord`, `CollectionResult`), ABCs (`BaseCollector`, `BaseExporter`, `RedshiftConnector`), registries, `MonitoringEngine` | `config`, `utils` |
| **Connector Layer** | `redwatch.connectors` | Redshift Data API async execution, polling, pagination, throttling retries, Provisioned vs Serverless adapters, capability-aware SQL loading, CW metrics reader | `core`, `config`, `utils` |
| **Collector Layer** | `redwatch.collectors` | Independent plugins collecting storage, query performance, query resources, cluster health, workload, and table health | `core`, `connectors`, `utils` |
| **Processing Layer** | `redwatch.processing` | Unit conversion, timestamp normalization, deduplication, percentiles (`p50`/`p95`/`p99`), growth calculation, threshold violation tagging | `core`, `utils` |
| **Exporter Layer** | `redwatch.exporters` | Independent strategy implementations for CloudWatch Metrics/Logs, S3 Parquet, and Prometheus; isolated failure handling | `core`, `processing`, `utils` |
| **Dashboard & Alerts** | `redwatch.dashboard`, `redwatch.alerts` | `RedWatch-Redshift-360` CloudWatch dashboard builder (with disabled-collector placeholders), Logs Insights queries, Grafana JSON, CloudWatch Alarm & SNS specs | `config`, `core` |
| **Optional Integrations** | `redwatch.integrations` | Isolated AWS Glue & Apache Iceberg starter scripts and catalog helpers (never imported by core Redshift monitoring) | Standalone / `utils` |
| **Utilities** | `redwatch.utils` | Structured JSON logging with correlation IDs, query text & secret redaction, typed exception hierarchy, exponential backoff with jitter | Stdlib only |

---

## 3. Standard Data Contract

Every collector produces a list of `MetricRecord` objects (defined in `redwatch.core.models` using Pydantic v2):

- `schema_version`: `"1.0.0"`
- `platform`: `"redshift"`
- `deployment_type`: `"provisioned"` | `"serverless"`
- `account_id`: AWS Account ID (optional, populated at runtime when available)
- `region`: AWS Region
- `cluster_id`: Cluster identifier or Serverless workgroup name
- `database`: Target Redshift database name
- `collector`: Collector plugin identifier (e.g. `"storage"`, `"query_performance"`)
- `metric_name`: Canonical snake_case metric name (e.g. `"schema_storage_gb"`)
- `metric_value`: Numeric float value
- `unit`: Normalized unit enum (`Count`, `Seconds`, `Milliseconds`, `Bytes`, `Megabytes`, `Gigabytes`, `Percent`, `None`)
- `timestamp`: Timezone-aware UTC `datetime` serialized as ISO-8601
- `dimensions`: Low-cardinality key-value pairs safe for CloudWatch Dimensions
- `metadata`: Rich, high-cardinality context (e.g. `query_id`, redacted `query_text`, `table`, `user`) routed to S3 Parquet and CloudWatch Logs—never pushed as CloudWatch Metric dimensions.
- `record_type`: `"metric"` (publishable to CloudWatch + S3) or `"detail"` (high-cardinality log/Parquet event only, e.g. per-query rows).

---

## 4. Key Design Decisions

1. **Redshift Data API as Default Connector**: Avoids VPC/subnet/security-group placement requirements for Lambda by default and eliminates persistent DB driver dependencies (`psycopg2`) in deployment bundles. Supports IAM auth (Provisioned & Serverless) and Secrets Manager ARNs.
2. **SYS Views Primary, SVV/STL Fallback**: Uses Amazon Redshift's unified `SYS_*` monitoring views (`SYS_QUERY_HISTORY`, `SYS_QUERY_DETAIL`) where available on both Provisioned and Serverless, paired with `SVV_TABLE_INFO` / `PG_DATABASE` / `STV_*` capability mapping.
3. **Strict Cardinality Guardrails**: CloudWatch custom metrics charge per unique metric+dimension combination. Per-query records are aggregated (`p50`, `p95`, `max`, `count`, `sum`) for CloudWatch Metrics, while individual top-N queries and table details are stored in S3 Parquet and CloudWatch Logs Insights.
4. **Independent Failure Isolation**: If a collector fails (e.g., missing permission on one view), other collectors still run and a `collector_health` metric (`0` or `1`) is emitted. If an exporter fails, remaining exporters still execute.
5. **Read-Only Guarantee**: RedWatch never issues `CANCEL`, `VACUUM`, `ANALYZE`, `DELETE`, `DROP`, or DDL statements against Redshift.

For detailed trade-offs, see the Architecture Decision Records in `docs/adr/`:
- [ADR-0001: Core Engine & Plugin Architecture](adr/0001-core-architecture.md)
- [ADR-0002: Redshift Data API & SQL Compatibility](adr/0002-redshift-data-api.md)
- [ADR-0003: Metric Cardinality, CloudWatch Costs & S3 Parquet](adr/0003-metric-cardinality-and-storage.md)
