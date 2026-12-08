# Troubleshooting Guide

## 1. `permission denied for relation svv_table_info` or empty `SYS_QUERY_HISTORY`
- Ensure the Redshift user (`redwatch_monitor`) has system monitoring privileges:
  ```sql
  GRANT ROLE sys:monitor TO redwatch_monitor;
  GRANT SELECT ON svv_table_info TO redwatch_monitor;
  ```
- Note that `SVV_TABLE_INFO` omits tables with 0 rows.

## 2. `Redshift Data API execute_statement failed: AccessDeniedException`
- Verify the runtime IAM role includes `redshift-data:ExecuteStatement`, `DescribeStatement`, `GetStatementResult`, and `redshift:GetClusterCredentials` (Provisioned) or `redshift-serverless:GetCredentials` (Serverless).

## 3. CloudFormation Stack Rollback (`CREATE_FAILED`)
- Check CloudFormation stack events for the failed nested stack (`IamStack`, `LambdaStack`, etc.).
- Verify `TemplatesBucketName` exists in the **same AWS region** where you are deploying the stack, and that `cloudformation/nested/*.yaml` and `lambda/collector.zip` were uploaded under `TemplatesPrefix`.
- If deploying with restricted IAM rights, pass `--existing-role-arn` to `redwatch deploy` (or `ExistingRuntimeRoleArn` parameter in CloudFormation).

## 4. Dashboard Shows "Data Unavailable" on a Panel
- RedWatch intentionally renders a "Collector disabled — data unavailable" notice instead of misleading zeros when a collector is turned off in `redwatch.yaml`. Enable that collector and re-run `redwatch dashboard --publish` or `redwatch upgrade`.

## 5. `StatementTimeoutError` on Large Clusters
- Increase `redshift.query_timeout_seconds` (default `60.0`) or reduce `collectors.query_performance.lookback_minutes` / `top_n`.
