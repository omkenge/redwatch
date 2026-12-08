# Terraform Deployment

The `infrastructure/terraform/` module provisions the same logical resources as the CloudFormation stack.

## Prerequisites

1. Build `dist/lambda/collector.zip` (including pure-Python dependencies):
   ```bash
   python scripts/build_release.py --include-lambda-deps
   ```
2. Ensure Terraform `>= 1.6.0` is installed.

## Usage

```bash
cd infrastructure/terraform
terraform init
terraform plan \
  -var="aws_region=ap-south-1" \
  -var="environment=production" \
  -var="redshift_deployment_type=provisioned" \
  -var="cluster_identifier=analytics-cluster" \
  -var="database_name=dev" \
  -var="db_user=redwatch_monitor" \
  -var="lambda_package_path=../../dist/lambda/collector.zip"

terraform apply
```

## Outputs

- `lambda_function_arn`
- `dashboard_name`
- `detail_log_group_name`
- `alerts_topic_arn`
- `historical_s3_bucket`
