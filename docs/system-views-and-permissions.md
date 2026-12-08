# System Views, Permissions & Deployment Compatibility

## Redshift Database Setup (Least Privilege)

```sql
CREATE USER redwatch_monitor PASSWORD DISABLE;
GRANT ROLE sys:monitor TO redwatch_monitor;
GRANT SELECT ON svv_table_info TO redwatch_monitor;
-- Optional for Provisioned slice-level skew:
GRANT SELECT ON svv_diskusage TO redwatch_monitor;
```

## Required AWS IAM Permissions

- **Redshift Data API**: `redshift-data:ExecuteStatement`, `DescribeStatement`, `GetStatementResult`, `redshift:GetClusterCredentials` / `redshift-serverless:GetCredentials`
- **Cluster & Metrics**: `redshift:DescribeClusters`, `redshift-serverless:GetWorkgroup`, `cloudwatch:GetMetricStatistics`
- **Secrets Manager** (only when `auth="secrets_manager"`): `secretsmanager:GetSecretValue`

## Provisioned vs. Serverless Compatibility

| Source / Metric | Provisioned | Serverless | Notes |
|---|---|---|---|
| `SYS_QUERY_HISTORY`, `SYS_QUERY_DETAIL`, `SYS_QUERY_TEXT` | Yes | Yes | Primary query extraction source |
| `SVV_TABLE_INFO`, `SVV_TABLES`, `SVV_COLUMNS` | Yes | Yes | Physical table stats & schemas |
| `SVL_QUERY_SUMMARY`, `STV_INFLIGHT`, `STL_WLM_QUERY`, `SVV_DISKUSAGE` | Yes | No | Raises `UnsupportedCapabilityError` or falls back cleanly |
| `AWS/Redshift` (`CPUUtilization`, `PercentageDiskSpaceUsed`, IOPS) | Yes | No | Raises `UnsupportedCapabilityError` on Serverless |
| `AWS/Redshift-Serverless` (`ComputeCapacity`, `QueriesRunning`, `QueriesQueued`) | No | Yes | Raises `UnsupportedCapabilityError` on Provisioned |
