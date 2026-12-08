# Redshift Compatibility & Networking

## Supported Deployment Types

| Feature | Redshift Provisioned | Redshift Serverless |
|---|---|---|
| Connection Transport | Redshift Data API (`ClusterIdentifier`) | Redshift Data API (`WorkgroupName`) |
| IAM Auth | `DbUser` + `redshift:GetClusterCredentials` | `redshift-serverless:GetCredentials` |
| Secrets Manager Auth | `SecretArn` | `SecretArn` |
| Query History & Detail | `SYS_QUERY_HISTORY`, `SYS_QUERY_DETAIL` | `SYS_QUERY_HISTORY`, `SYS_QUERY_DETAIL` |
| Session Probe | `SYS_SESSION_HISTORY` | `SYS_SESSION_HISTORY` |
| Table Storage & Health | `SVV_TABLE_INFO` | `SVV_TABLE_INFO` |
| CloudWatch Namespace | `AWS/Redshift` (`CPUUtilization`, `PercentageDiskSpaceUsed`, `DatabaseConnections`, `HealthStatus`) | `AWS/Redshift-Serverless` (`ComputeCapacity`, `DatabaseConnections`, `QueriesRunning`, `QueriesQueued`) |

## Private Networking Note (Data API vs Direct TCP)

RedWatch uses the **AWS Redshift Data API** by default. Unlike direct JDBC/ODBC connections over TCP port 5439, the Redshift Data API communicates with the AWS `redshift-data` regional HTTPS endpoint and manages cluster/workgroup execution inside AWS. Therefore:
- The RedWatch Lambda function does **not** require VPC attachment by default.
- In restricted VPCs with no internet egress (e.g., self-hosted ECS/Docker runners), attach an **Interface VPC Endpoint** (`com.amazonaws.<region>.redshift-data`) and endpoints for `monitoring` (CloudWatch), `logs`, and `s3`.

## System View Visibility

- `SYS_QUERY_HISTORY` and `SYS_QUERY_DETAIL` show all users' queries only to superusers or users granted the `SYS:MONITOR` role (`GRANT ROLE sys:monitor TO redwatch_monitor;`).
- `SVV_TABLE_INFO` requires superuser or explicit `SELECT` grant and omits completely empty (0-row) tables.
