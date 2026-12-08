# RedWatch — Simple Python Library for Redshift KPIs & Metadata

`redwatch` is a lightweight Python library for extracting **Amazon Redshift KPIs and cluster metadata** (Provisioned and Serverless) using only the **AWS Redshift Data API**.

No Lambda, no CloudFormation, no Terraform, no Docker, no VPC peering, and no ODBC/JDBC drivers required.

---

## Why Use RedWatch?

- **Minimum Cloud Services**: Uses **only** your existing Amazon Redshift cluster/workgroup + AWS **Redshift Data API** (`boto3`). Zero extra infrastructure to deploy or pay for.
- **One Simple Python API**: Import `RedWatchClient` and call only the KPI or metadata method you need (`get_kpi`, `get_kpis`, `run_custom_kpi`, `get_storage_metadata`, `get_slow_queries`, `get_table_health`, `get_workload_summary`).
- **Useful Out-of-the-Box KPIs**: 15 ready-to-use KPIs for **VPs / Leadership**, **Data Engineers**, **DBAs**, and **FinOps**—plus the ability for any developer to pass custom read-only SQL KPIs.
- **Safe by Default**: Strictly read-only (`SELECT` / `WITH` only; writes, DDL, `COPY`, `UNLOAD`, `CALL`, and multi-statement queries are blocked) and automatically redacts string literals and credentials from SQL text and errors.

---

## Minimum AWS Setup (Where to Start)

You only need **two tiny things** in AWS—no extra cloud services:

### 1. Create a Read-Only Monitoring User in Redshift
Run this once as a Redshift admin:

```sql
CREATE USER redwatch_monitor PASSWORD DISABLE;
GRANT ROLE sys:monitor TO redwatch_monitor;
GRANT SELECT ON svv_table_info TO redwatch_monitor;
```

### 2. Minimal IAM Policy for Your Developer Role / User
Attach this least-privilege policy to the IAM user/role running your Python code:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "redshift-data:ExecuteStatement",
      "Resource": [
        "arn:aws:redshift:*:*:cluster:*",
        "arn:aws:redshift-serverless:*:*:workgroup/*"
      ]
    },
    {
      "Effect": "Allow",
      "Action": [
        "redshift-data:DescribeStatement",
        "redshift-data:GetStatementResult"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "redshift:GetClusterCredentials",
        "redshift-serverless:GetCredentials"
      ],
      "Resource": [
        "arn:aws:redshift:*:*:cluster:*",
        "arn:aws:redshift:*:*:dbname:*/*",
        "arn:aws:redshift:*:*:dbuser:*/*",
        "arn:aws:redshift-serverless:*:*:workgroup/*"
      ]
    }
  ]
}
```

> Using AWS Secrets Manager instead of IAM DB auth? Swap `GetClusterCredentials`/`GetCredentials` for `secretsmanager:GetSecretValue` on your secret ARN and pass `secret_arn="..."`.

---

## How to Start (3 Steps)

### Step 1: Install
```bash
pip install -e .
```
Only two runtime dependencies: `boto3` and `pydantic`.

### Step 2: Connect
```python
from redwatch import RedWatchClient

# Provisioned Redshift cluster (IAM auth)
rw = RedWatchClient.provisioned(
    cluster_identifier="analytics-cluster",
    database="dev",
    db_user="redwatch_monitor",
    region="ap-south-1",
)

# Or Redshift Serverless workgroup
# rw = RedWatchClient.serverless(
#     workgroup_name="analytics-wg",
#     database="dev",
#     region="ap-south-1",
# )

# Verify connectivity (runs SELECT 1)
assert rw.ping()
```

### Step 3: Call Any KPI or Metadata API You Want

```python
# 1. Fetch a single KPI
sla = rw.get_kpi("query_sla_compliance_pct", sla_seconds=30.0)
print(f"{sla.name}: {sla.value}{sla.unit}")

# 2. Fetch KPIs by role/audience: "vp", "data_engineering", "finops", or "dba"
vp_kpis = rw.get_kpis(audience="vp")
for name, result in vp_kpis.items():
    print(f"{name} = {result.value} ({result.unit})")

# 3. Pick only the exact KPIs you want
custom_set = rw.get_kpis(names=["query_sla_compliance_pct", "queue_wait_ratio_pct", "wasted_scan_gb"])

# 4. Run ANY custom read-only SQL KPI
bi_count = rw.run_custom_kpi(
    name="bi_select_1h",
    sql="SELECT COUNT(*) AS kpi_value FROM sys_query_history WHERE query_type = 'SELECT' AND start_time >= DATEADD(minute, -60, GETDATE())",
    unit="Count",
)
```

---

## Recommended Developer Usage

| Use Case | Method to Call | What You Get |
|---|---|---|
| **Browse all KPIs** | `RedWatchClient.available_kpis(audience="vp")` | List of KPI names, units, audiences, descriptions |
| **VP / Leadership report** | `rw.get_kpis(audience="vp")` | SLA compliance %, reliability %, P95 latency, ETL failure %, wasted scan GB, cost USD |
| **Data Engineering debug** | `rw.get_kpis(audience="data_engineering")` + `rw.get_slow_queries(top_n=10)` | Queue wait %, spill %, 0-row heavy scans, ETL runtime, redacted slow SQL |
| **FinOps cost check** | `rw.get_kpis(audience="finops")` | Total TB scanned, wasted GB from failed/cancelled queries, estimated USD |
| **DBA table maintenance** | `rw.get_table_health(top_n_tables=25)` | `unsorted_pct`, `stats_off_pct`, `skew_rows`, `needs_vacuum`, `needs_analyze` |
| **Storage footprint** | `rw.get_storage_metadata(top_n_tables=25)` | Total GB, per-schema GB, largest tables |
| **Live concurrency** | `rw.get_workload_summary(lookback_minutes=15)` | Active, queued, completed, failed queries, throughput/min, avg queue wait |
| **Custom SQL KPI** | `rw.run_custom_kpi(name, sql)` | Scalar result from any read-only `SELECT` / `WITH` query |

---

## Built-In KPI Catalog

| KPI Name | Audience | Unit | Description |
|---|---|---|---|
| `query_sla_compliance_pct` | `vp`, `data_engineering` | `Percent` | % of completed queries finishing within `sla_seconds` |
| `query_success_rate_pct` | `vp`, `dba` | `Percent` | % of finished queries succeeding without failure/cancellation |
| `p95_query_execution_seconds` | `vp`, `data_engineering` | `Seconds` | 95th percentile query execution time |
| `p99_query_execution_seconds` | `data_engineering`, `dba` | `Seconds` | 99th percentile tail query execution time |
| `queue_wait_ratio_pct` | `data_engineering`, `dba` | `Percent` | % of total elapsed time spent waiting in queues |
| `etl_pipeline_queries_count` | `data_engineering` | `Count` | `COPY`, `UNLOAD`, `INSERT`, `UPDATE`, `DELETE`, `MERGE`, `CTAS` count |
| `etl_avg_duration_seconds` | `data_engineering` | `Seconds` | Average execution time of ETL/DML queries |
| `etl_failure_rate_pct` | `vp`, `data_engineering` | `Percent` | Failure rate % for ETL/pipeline queries |
| `bi_select_queries_count` | `vp`, `data_engineering` | `Count` | Analytical `SELECT` query volume |
| `active_distinct_users_count` | `vp`, `finops` | `Count` | Distinct `user_id`s running queries |
| `spill_query_ratio_pct` | `data_engineering`, `dba` | `Percent` | % of queries spilling to disk |
| `zero_row_heavy_scan_queries_count` | `data_engineering`, `finops` | `Count` | Heavy scans ($\ge$ `high_scan_mb_threshold`) returning 0 rows |
| `total_data_scanned_tb` | `vp`, `finops` | `Count` | Total TB scanned in the window |
| `wasted_scan_gb` | `vp`, `finops` | `Gigabytes` | GB scanned by failed or cancelled queries |
| `estimated_query_scan_cost_usd` | `vp`, `finops` | `None` | Estimated scan cost (`total_data_scanned_tb * cost_per_tb_scanned_usd`) |

---

## Project Layout

```text
src/redwatch/
├── client.py      # RedWatchClient — start here!
├── kpis.py        # 15 built-in KPIs + register_kpi() for custom Python KPIs
├── connector.py   # Async Redshift Data API client with retries & pagination
├── models.py      # Pydantic response models
├── sql_guard.py   # Strict read-only SQL validator & safe sql/ loader
├── redaction.py   # Credential & SQL literal redaction
└── errors.py      # Typed exceptions
sql/               # Read-only Redshift SQL queries
```

## Development & Tests

```bash
pip install -e ".[dev]"
pytest
ruff check src tests
mypy src
```

Licensed under the [Apache License 2.0](LICENSE).
