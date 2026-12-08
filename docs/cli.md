# CLI Reference

All RedWatch commands are available via the `redwatch` entrypoint.

## Commands

### `redwatch init`
Interactive wizard (or `--non-interactive`) that asks for AWS region, Provisioned vs Serverless, attempts resource discovery if IAM permits, and writes `redwatch.yaml`.

```bash
redwatch init
# Non-interactive example:
redwatch init --region ap-south-1 --type provisioned --target-id analytics-cluster --db-user redwatch_monitor --non-interactive
```

### `redwatch configure`
Updates S3 export, CloudWatch namespace, or SNS alert email in an existing `redwatch.yaml`.

```bash
redwatch configure --config redwatch.yaml --enable-s3 --s3-bucket my-redwatch-history --alert-email ops@example.com
```

### `redwatch validate`
Validates YAML schema, AWS STS credentials, IAM permissions (best-effort `SimulatePrincipalPolicy`), and Redshift Data API connectivity (`SELECT 1`).

```bash
redwatch validate --config redwatch.yaml
redwatch validate --config redwatch.yaml --skip-connectivity
```

### `redwatch deploy`
Creates/verifies an encrypted S3 artifact bucket, builds `collector.zip`, uploads CloudFormation templates + Lambda bundle to S3, deploys the root CloudFormation stack, and outputs the CloudWatch dashboard URL.

```bash
redwatch deploy --config redwatch.yaml
# Using a pre-created least-privilege Lambda IAM role:
redwatch deploy --config redwatch.yaml --existing-role-arn arn:aws:iam::123456789012:role/redwatch-runtime-role
```

### `redwatch status`
Displays CloudFormation stack status and stack outputs (`LambdaFunctionArn`, `DashboardName`, `AlertsTopicArn`, `HistoricalS3Bucket`).

### `redwatch dashboard`
Prints the CloudWatch dashboard URL, exports CloudWatch/Grafana JSON files, or pushes the dashboard directly via `--publish`.

```bash
redwatch dashboard --config redwatch.yaml --publish
redwatch dashboard --config redwatch.yaml --export-json cw.json --grafana-json gf.json
```

### `redwatch upgrade`
Re-packages and updates an existing CloudFormation stack with current RedWatch code and configuration.

### `redwatch uninstall`
Deletes the RedWatch CloudFormation stack (`--yes` skips confirmation). Historical S3 buckets created by `s3.yaml` use `DeletionPolicy: Retain` so historical data is never accidentally deleted.

### `redwatch run`
Executes the shared `MonitoringEngine` directly (local testing or Docker container mode):

```bash
redwatch run --config redwatch.yaml
redwatch run --config redwatch.yaml --loop --interval 300
```
