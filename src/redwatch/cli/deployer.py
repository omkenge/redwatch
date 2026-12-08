"""CloudFormation stack deployment, S3 bundle upload, status, and cleanup."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from redwatch.config.schema import RedWatchConfig
from redwatch.types import RedshiftDeploymentType
from redwatch.utils.errors import DeploymentError


def resolve_project_asset_dir(subpath: str) -> Path:
    """Locate infrastructure/ or sql/ or deployment/ relative to repo or cwd."""
    candidates = [
        Path.cwd() / subpath,
        Path(__file__).resolve().parents[3] / subpath,
    ]
    for path in candidates:
        if path.exists():
            return path
    raise DeploymentError(f"Unable to locate RedWatch asset directory: {subpath}")


def build_lambda_bundle(output_zip: Path, *, include_deps: bool = False) -> Path:
    """Package RedWatch source, SQL files, and Lambda handler into collector.zip."""
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    src_pkg = resolve_project_asset_dir("src/redwatch")
    sql_dir = resolve_project_asset_dir("sql")
    handler_file = resolve_project_asset_dir("deployment/lambda/handler.py")

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "stage"
        stage.mkdir(parents=True, exist_ok=True)

        if include_deps:
            subprocess.run(  # noqa: S603
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "install",
                    "--no-cache-dir",
                    "--target",
                    str(stage),
                    "pydantic>=2.6.0,<3.0.0",
                    "pyyaml>=6.0.1,<7.0.0",
                ],
                check=True,
                capture_output=True,
                text=True,
            )

        shutil.copytree(
            src_pkg, stage / "redwatch", ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
        )
        shutil.copytree(sql_dir, stage / "sql")
        shutil.copy2(handler_file, stage / "handler.py")

        with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in sorted(stage.rglob("*")):
                if item.is_file():
                    zf.write(item, arcname=item.relative_to(stage).as_posix())

    return output_zip


def ensure_artifact_bucket(session: boto3.Session, bucket_name: str, region: str) -> str:
    """Create a private encrypted S3 artifact bucket if it does not already exist."""
    s3 = session.client("s3", region_name=region)
    try:
        s3.head_bucket(Bucket=bucket_name)
        return bucket_name
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        if code not in {"404", "NoSuchBucket"}:
            raise DeploymentError(
                f"Cannot access S3 artifact bucket '{bucket_name}': {exc}"
            ) from exc

    create_kwargs: dict[str, Any] = {"Bucket": bucket_name}
    if region != "us-east-1":
        create_kwargs["CreateBucketConfiguration"] = {"LocationConstraint": region}
    try:
        s3.create_bucket(**create_kwargs)
        s3.put_public_access_block(
            Bucket=bucket_name,
            PublicAccessBlockConfiguration={
                "BlockPublicAcls": True,
                "IgnorePublicAcls": True,
                "BlockPublicPolicy": True,
                "RestrictPublicBuckets": True,
            },
        )
        s3.put_bucket_encryption(
            Bucket=bucket_name,
            ServerSideEncryptionConfiguration={
                "Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]
            },
        )
        s3.put_bucket_policy(
            Bucket=bucket_name,
            Policy=json.dumps(
                {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Sid": "EnforceTLSOnly",
                            "Effect": "Deny",
                            "Principal": "*",
                            "Action": "s3:*",
                            "Resource": [
                                f"arn:aws:s3:::{bucket_name}",
                                f"arn:aws:s3:::{bucket_name}/*",
                            ],
                            "Condition": {"Bool": {"aws:SecureTransport": "false"}},
                        }
                    ],
                }
            ),
        )
    except (ClientError, BotoCoreError) as exc:
        raise DeploymentError(f"Failed creating artifact bucket '{bucket_name}': {exc}") from exc
    return bucket_name


def upload_deployment_assets(
    session: boto3.Session,
    *,
    bucket_name: str,
    prefix: str,
    region: str,
    lambda_zip: Path,
) -> dict[str, str]:
    """Upload CloudFormation templates and Lambda ZIP to S3."""
    s3 = session.client("s3", region_name=region)
    cfn_dir = resolve_project_asset_dir("infrastructure/cloudformation")
    clean_prefix = prefix.strip("/")
    sse_args = {"ServerSideEncryption": "AES256"}
    uploaded: dict[str, str] = {}

    for yaml_file in sorted(cfn_dir.rglob("*.yaml")):
        rel = yaml_file.relative_to(cfn_dir).as_posix()
        key = f"{clean_prefix}/cloudformation/{rel}"
        s3.upload_file(str(yaml_file), bucket_name, key, ExtraArgs=sse_args)
        uploaded[rel] = f"s3://{bucket_name}/{key}"

    lambda_key = f"{clean_prefix}/lambda/collector.zip"
    s3.upload_file(str(lambda_zip), bucket_name, lambda_key, ExtraArgs=sse_args)
    uploaded["lambda/collector.zip"] = f"s3://{bucket_name}/{lambda_key}"
    return uploaded


def build_cfn_parameters(
    config: RedWatchConfig,
    *,
    templates_bucket: str,
    templates_prefix: str = "redwatch-aws",
    existing_role_arn: str = "",
) -> list[dict[str, str]]:
    """Map RedWatchConfig fields to CloudFormation root stack Parameters."""
    intervals = [
        getattr(config.collectors, name).interval_seconds
        for name in config.collectors.enabled_names()
    ]
    interval_minutes = max(1, (min(intervals) // 60) if intervals else 15)

    params = {
        "Environment": config.project.environment
        if config.project.environment in {"dev", "staging", "production"}
        else "production",
        "AwsRegion": config.aws.region,
        "RedshiftDeploymentType": config.redshift.type.value,
        "ClusterIdentifier": config.redshift.cluster_identifier or "",
        "WorkgroupName": config.redshift.workgroup_name or "",
        "DatabaseName": config.redshift.database,
        "AuthenticationMode": config.redshift.authentication.value,
        "DbUser": config.redshift.db_user or "redwatch_monitor",
        "SecretArn": config.redshift.secret_arn or "",
        "MonitoringIntervalMinutes": str(interval_minutes),
        "EnabledCollectors": ",".join(config.collectors.enabled_names()),
        "CloudWatchNamespace": config.exporters.cloudwatch.namespace,
        "EnableS3Export": "true" if config.exporters.s3.enabled else "false",
        "S3BucketName": config.exporters.s3.bucket or "",
        "RetentionPeriodDays": str(config.exporters.s3.retention_days),
        "CpuThreshold": str(int(config.alerts.cpu_threshold)),
        "StorageThreshold": str(int(config.alerts.storage_threshold)),
        "QueryDurationThresholdSeconds": str(int(config.alerts.query_duration_seconds)),
        "AlertEmail": config.alerts.notification_email or "",
        "ExistingRuntimeRoleArn": existing_role_arn,
        "TemplatesBucketName": templates_bucket,
        "TemplatesPrefix": templates_prefix.strip("/"),
    }
    return [{"ParameterKey": k, "ParameterValue": v} for k, v in params.items()]


def stack_name_for(config: RedWatchConfig) -> str:
    """Deterministic CloudFormation stack name for a RedWatch environment."""
    return f"{config.project.name}-{config.project.environment}".lower()


def deploy_stack(
    session: boto3.Session,
    config: RedWatchConfig,
    *,
    templates_bucket: str,
    templates_prefix: str = "redwatch-aws",
    existing_role_arn: str = "",
    wait: bool = True,
) -> dict[str, Any]:
    """Create or update the RedWatch CloudFormation stack."""
    cfn = session.client("cloudformation", region_name=config.aws.region)
    stack_name = stack_name_for(config)
    template_url = (
        f"https://{templates_bucket}.s3.{config.aws.region}.amazonaws.com/"
        f"{templates_prefix.strip('/')}/cloudformation/main.yaml"
    )
    params = build_cfn_parameters(
        config,
        templates_bucket=templates_bucket,
        templates_prefix=templates_prefix,
        existing_role_arn=existing_role_arn,
    )

    exists = False
    try:
        cfn.describe_stacks(StackName=stack_name)
        exists = True
    except ClientError as exc:
        if "does not exist" not in str(exc):
            raise DeploymentError(f"Failed inspecting stack '{stack_name}': {exc}") from exc

    try:
        if exists:
            try:
                resp = cfn.update_stack(
                    StackName=stack_name,
                    TemplateURL=template_url,
                    Parameters=params,
                    Capabilities=["CAPABILITY_NAMED_IAM"],
                )
                waiter_name = "stack_update_complete"
            except ClientError as exc:
                if "No updates are to be performed" in str(exc):
                    return get_stack_status(session, config)
                raise
        else:
            resp = cfn.create_stack(
                StackName=stack_name,
                TemplateURL=template_url,
                Parameters=params,
                Capabilities=["CAPABILITY_NAMED_IAM"],
                OnFailure="ROLLBACK",
            )
            waiter_name = "stack_create_complete"

        if wait:
            waiter = cfn.get_waiter(waiter_name)
            waiter.wait(StackName=stack_name)
        return {
            "stack_id": resp.get("StackId"),
            "stack_name": stack_name,
            **get_stack_status(session, config),
        }
    except (ClientError, BotoCoreError) as exc:
        raise DeploymentError(f"CloudFormation deployment failed: {exc}") from exc


def get_stack_status(session: boto3.Session, config: RedWatchConfig) -> dict[str, Any]:
    """Return CloudFormation stack status and outputs."""
    cfn = session.client("cloudformation", region_name=config.aws.region)
    stack_name = stack_name_for(config)
    try:
        resp = cfn.describe_stacks(StackName=stack_name)
        stack = resp["Stacks"][0]
        outputs = {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}
        return {
            "exists": True,
            "stack_name": stack_name,
            "status": stack.get("StackStatus"),
            "outputs": outputs,
        }
    except ClientError as exc:
        if "does not exist" in str(exc):
            return {
                "exists": False,
                "stack_name": stack_name,
                "status": "NOT_DEPLOYED",
                "outputs": {},
            }
        raise DeploymentError(f"Failed reading stack status: {exc}") from exc


def delete_stack(session: boto3.Session, config: RedWatchConfig, *, wait: bool = True) -> str:
    """Delete the RedWatch CloudFormation stack."""
    cfn = session.client("cloudformation", region_name=config.aws.region)
    stack_name = stack_name_for(config)
    try:
        cfn.delete_stack(StackName=stack_name)
        if wait:
            cfn.get_waiter("stack_delete_complete").wait(StackName=stack_name)
        return stack_name
    except (ClientError, BotoCoreError) as exc:
        raise DeploymentError(f"Failed deleting stack '{stack_name}': {exc}") from exc


def build_dashboard_url(region: str, dashboard_name: str) -> str:
    """Construct the AWS Console CloudWatch Dashboard URL."""
    return (
        f"https://{region}.console.aws.amazon.com/cloudwatch/home"
        f"?region={region}#dashboards:name={dashboard_name}"
    )


def default_artifact_bucket_name(account_id: str, region: str) -> str:
    """Generate deterministic S3 artifact bucket name."""
    return f"redwatch-artifacts-{account_id}-{region}"


def infer_target_label(config: RedWatchConfig) -> str:
    """Human-readable label for CLI display."""
    kind = (
        "Provisioned Cluster"
        if config.redshift.type == RedshiftDeploymentType.PROVISIONED
        else "Serverless Workgroup"
    )
    return f"{kind}: {config.redshift.target_id}"
