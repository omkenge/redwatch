# Installation Guide

RedWatch supports five installation and deployment paths, all executing the same shared monitoring engine.

## Prerequisites

- **AWS Account** with an Amazon Redshift Provisioned cluster or Redshift Serverless workgroup.
- **Redshift Database Permissions**: Create a dedicated read-only monitoring user (or grant `SELECT` on `SYS_QUERY_HISTORY`, `SYS_QUERY_DETAIL`, `SYS_SESSION_HISTORY`, `SVV_TABLE_INFO`) — see [security.md](security.md).
- **AWS Credentials** configured via IAM role, SSO, or local AWS CLI profile.

## 1. Python CLI (`pip install redwatch`)

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install redwatch       # Optional extras: pip install "redwatch[all]"
```

Verify installation:

```bash
redwatch --help
redwatch --version
```

## 2. CloudFormation Deployment

Deploy `infrastructure/cloudformation/main.yaml` after uploading nested templates and `lambda/collector.zip` to S3, or let `redwatch deploy` automate the upload and stack launch. See [cloudformation.md](cloudformation.md).

## 3. S3 Downloadable Release Package

Download `redwatch-aws-<version>.zip` from GitHub Releases, verify `SHA256SUMS.txt`, extract, upload to S3, and deploy CloudFormation. See [s3-deployment.md](s3-deployment.md).

## 4. Docker / Self-Hosted

Run `docker compose up -d` or `docker run --env-file .env redwatch:1.0.0`. See [docker.md](docker.md).

## 5. Terraform

Deploy the Terraform module in `infrastructure/terraform/`. See [terraform.md](terraform.md).
