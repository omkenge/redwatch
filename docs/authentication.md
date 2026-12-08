# Authentication Guide

Redwatch supports five authentication patterns:

1. **Provisioned IAM (Redshift Data API)**
   ```python
   rw = RedshiftWatch(
       cluster_identifier="prod-cluster",
       database="analytics",
       db_user="redwatch_monitor",
       region="ap-south-1",
       auth="iam",
   )
   ```
2. **Serverless IAM (Redshift Data API)**
   ```python
   rw = RedshiftWatch(
       workgroup_name="analytics-wg",
       database="dev",
       region="ap-south-1",
       deployment_type="serverless",
       auth="iam",
   )
   ```
3. **AWS Profiles & STS AssumeRole**
   ```python
   rw = RedshiftWatch(
       cluster_identifier="prod-cluster",
       database="analytics",
       db_user="redwatch_monitor",
       region="ap-south-1",
       profile="data-ops",
       assume_role_arn="arn:aws:iam::123456789012:role/RedwatchReadOnly",
   )
   ```
4. **AWS Secrets Manager**
   ```python
   rw = RedshiftWatch(
       cluster_identifier="prod-cluster",
       database="analytics",
       secret_arn="arn:aws:secretsmanager:ap-south-1:123456789012:secret:redwatch/creds",
       region="ap-south-1",
       auth="secrets_manager",
   )
   ```
5. **Direct Host / Password (Read-Only Session)**
   Requires `pip install "Redwatch[direct]"`.
   ```python
   rw = RedshiftWatch(
       host="cluster.abc.ap-south-1.redshift.amazonaws.com",
       port=5439,
       database="dev",
       user="redwatch_monitor",
       password="...",
       read_only=True,
   )
   ```
