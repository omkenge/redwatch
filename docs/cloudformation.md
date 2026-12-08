# CloudFormation Deployment

RedWatch uses a modular root stack (`infrastructure/cloudformation/main.yaml`) composing six nested stacks in `infrastructure/cloudformation/nested/`:

| Template | Purpose |
|---|---|
| `main.yaml` | Root orchestration stack wiring parameters, conditions, and outputs |
| `nested/iam.yaml` | Least-privilege Lambda execution role (or uses `ExistingRuntimeRoleArn`) + EventBridge Scheduler role |
| `nested/s3.yaml` | Optional private AES-256 encrypted S3 bucket with `PublicAccessBlock`, lifecycle retention, and TLS-only policy |
| `nested/lambda.yaml` | `python3.12` Lambda function running `handler.lambda_handler` |
| `nested/eventbridge.yaml` | `AWS::Scheduler::Schedule` triggering the collector on `MonitoringIntervalMinutes` |
| `nested/cloudwatch.yaml` | `/redwatch/<env>/redshift/details` Log Group and `RedWatch-Redshift-360-<env>` Dashboard |
| `nested/alarms.yaml` | SNS topic (KMS encrypted) + CloudWatch Alarms for CPU, storage, slow queries, and collector health |

## Deploying via AWS CLI

1. Upload `infrastructure/cloudformation/` and `lambda/collector.zip` to your S3 artifact bucket under prefix `redwatch-aws`.
2. Deploy the root stack:

```bash
aws cloudformation deploy \
  --stack-name redwatch-production \
  --template-file infrastructure/cloudformation/main.yaml \
  --capabilities CAPABILITY_NAMED_IAM \
  --parameter-overrides \
    Environment=production \
    AwsRegion=ap-south-1 \
    RedshiftDeploymentType=provisioned \
    ClusterIdentifier=analytics-cluster \
    DatabaseName=dev \
    DbUser=redwatch_monitor \
    TemplatesBucketName=my-redwatch-artifacts \
    TemplatesPrefix=redwatch-aws
```

3. Validate templates locally before changes:

```bash
cfn-lint infrastructure/cloudformation/main.yaml infrastructure/cloudformation/nested/*.yaml
```
