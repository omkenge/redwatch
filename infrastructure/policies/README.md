# RedWatch IAM Policies

RedWatch separates **deployment-time** permissions from **runtime** permissions so organizations can enforce strict least privilege.

## 1. `deployment-policy.json`
Used by engineers or CI/CD pipelines running `redwatch deploy`, `redwatch upgrade`, or `redwatch uninstall`:
- `cloudformation:*` scoped to `stack/redwatch-*/*`: manages root and nested stacks.
- `s3:*` scoped to `redwatch-*`: manages the private artifact bucket.
- `iam:*` scoped to `role/redwatch-*`: creates the Lambda runtime role and EventBridge scheduler role (not required if passing `--existing-role-arn`).
- `lambda:*` scoped to `function:redwatch-*`: creates/updates the collector Lambda.
- `scheduler:*` scoped to `schedule/default/redwatch-*`: creates/updates the EventBridge schedule.
- `cloudwatch:PutDashboard`, `PutMetricAlarm`, `logs:CreateLogGroup`, `sns:*`: provisions dashboard, log groups, and SNS alert topic.
- `redshift:DescribeClusters`, `redshift-serverless:ListWorkgroups`: optional read-only target discovery during `redwatch init`.

## 2. `runtime-policy.json`
Attached to the Lambda execution role (or Docker ECS task role) at runtime:
- `redshift-data:ExecuteStatement`, `DescribeStatement`, `GetStatementResult`, `ListStatements`: executes read-only monitoring SQL.
- `redshift:GetClusterCredentials` / `redshift-serverless:GetCredentials`: mints short-lived IAM database credentials.
- `cloudwatch:GetMetricStatistics`, `ListMetrics`: reads AWS-vended Redshift metrics.
- `cloudwatch:PutMetricData` (conditioned on `cloudwatch:namespace = RedWatch/Redshift`): publishes RedWatch metrics.
- `logs:CreateLogGroup`, `CreateLogStream`, `PutLogEvents` scoped to `/redwatch/*` and `/aws/lambda/redwatch-*`: writes detail logs for Logs Insights.
- `s3:PutObject`, `s3:ListBucket` scoped to `redwatch-*`: optional Parquet history export.
- `secretsmanager:GetSecretValue` scoped to `secret:redwatch/*`: optional Secrets Manager DB auth.
