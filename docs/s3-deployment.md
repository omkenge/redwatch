# S3 Release Bundle Deployment

RedWatch publishes a self-contained AWS release archive (`redwatch-aws-<version>.zip`) containing CloudFormation templates, pre-packaged Lambda code, SQL queries, dashboard JSON, IAM policies, and docs.

## Package Contents

```text
redwatch-aws/
  cloudformation/
    main.yaml
    nested/*.yaml
  lambda/
    collector.zip
  sql/*.sql
  dashboards/redshift-dashboard.json
  config/redwatch.example.yaml
  policies/
    deployment-policy.json
    runtime-policy.json
  docs/
    INSTALL.md
    TROUBLESHOOTING.md
  manifest.json
```

## Deployment Steps

1. Download `redwatch-aws-1.0.0.zip` and `SHA256SUMS.txt` from GitHub Releases and verify checksum:
   ```bash
   sha256sum -c SHA256SUMS.txt --ignore-missing
   ```
2. Extract the archive:
   ```bash
   unzip redwatch-aws-1.0.0.zip
   ```
3. Upload the extracted directory to a private S3 bucket in your target AWS region:
   ```bash
   aws s3 sync redwatch-aws/ s3://my-redwatch-artifacts-123456789012-ap-south-1/redwatch-aws/
   ```
4. Deploy `redwatch-aws/cloudformation/main.yaml` via AWS Console or `aws cloudformation deploy`, setting `TemplatesBucketName` to your bucket and `TemplatesPrefix` to `redwatch-aws`.

> **Security note:** Never embed credentials in the release ZIP. The Lambda function uses IAM role credentials or an existing `SecretArn`.
