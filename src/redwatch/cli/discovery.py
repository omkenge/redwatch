"""AWS resource discovery, credential verification, and Redshift connectivity checks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from redwatch.config.schema import RedWatchConfig
from redwatch.connectors import create_redshift_connector
from redwatch.utils.errors import ConnectorError


@dataclass(frozen=True)
class ValidationCheck:
    """Result of a single pre-flight validation check."""

    name: str
    passed: bool
    detail: str
    warning_only: bool = False


def discover_provisioned_clusters(session: boto3.Session, region: str) -> list[str]:
    """Discover Redshift provisioned cluster identifiers if caller has permission."""
    try:
        client = session.client("redshift", region_name=region)
        resp = client.describe_clusters()
        return [
            str(c["ClusterIdentifier"])
            for c in resp.get("Clusters", [])
            if c.get("ClusterIdentifier")
        ]
    except (ClientError, BotoCoreError):
        return []


def discover_serverless_workgroups(session: boto3.Session, region: str) -> list[str]:
    """Discover Redshift Serverless workgroup names if caller has permission."""
    try:
        client = session.client("redshift-serverless", region_name=region)
        resp = client.list_workgroups()
        return [
            str(w["workgroupName"])
            for w in resp.get("workgroups", [])
            if w.get("workgroupName")
        ]
    except (ClientError, BotoCoreError):
        return []


def validate_aws_credentials(session: boto3.Session, region: str) -> ValidationCheck:
    """Verify AWS credentials via sts:GetCallerIdentity."""
    try:
        sts = session.client("sts", region_name=region)
        ident = sts.get_caller_identity()
        return ValidationCheck(
            name="AWS Credentials",
            passed=True,
            detail=f"Account {ident.get('Account')} ({ident.get('Arn')})",
        )
    except (ClientError, BotoCoreError) as exc:
        return ValidationCheck(
            name="AWS Credentials",
            passed=False,
            detail=f"Failed sts:GetCallerIdentity: {exc}",
        )


def validate_redshift_connectivity(
    config: RedWatchConfig,
    session: boto3.Session,
) -> ValidationCheck:
    """Verify Redshift Data API connectivity with a read-only SELECT 1 probe."""
    try:
        client = session.client("redshift-data", region_name=config.aws.region)
        connector = create_redshift_connector(
            config.redshift,
            region=config.aws.region,
            client=client,
        )
        connector.connect()
        connector.close()
        return ValidationCheck(
            name="Redshift Data API Connectivity",
            passed=True,
            detail=(
                f"Connected to {config.redshift.type.value} "
                f"target '{config.redshift.target_id}'"
            ),
        )
    except (ConnectorError, ClientError, BotoCoreError) as exc:
        return ValidationCheck(
            name="Redshift Data API Connectivity",
            passed=False,
            detail=str(exc),
        )


def check_iam_permissions(session: boto3.Session, region: str) -> ValidationCheck:
    """Best-effort check of required IAM permissions (never assumes admin rights)."""
    try:
        sts = session.client("sts", region_name=region)
        arn = str(sts.get_caller_identity().get("Arn", ""))
        iam = session.client("iam", region_name=region)
        # Only works when caller has iam:SimulatePrincipalPolicy and ARN is a role/user
        if ":user/" not in arn and ":role/" not in arn:
            return ValidationCheck(
                name="IAM Permissions Check",
                passed=True,
                detail="Skipped simulation for assumed-role/federated session ARN",
                warning_only=True,
            )
        resp = iam.simulate_principal_policy(
            PolicySourceArn=arn,
            ActionNames=[
                "redshift-data:ExecuteStatement",
                "redshift-data:DescribeStatement",
                "redshift-data:GetStatementResult",
                "cloudwatch:PutMetricData",
                "cloudwatch:GetMetricStatistics",
            ],
        )
        denied = [
            res["EvalActionName"]
            for res in resp.get("EvaluationResults", [])
            if res.get("EvalDecision") != "allowed"
        ]
        if denied:
            return ValidationCheck(
                name="IAM Permissions Check",
                passed=False,
                detail=f"Missing IAM actions: {', '.join(denied)}",
            )
        return ValidationCheck(
            name="IAM Permissions Check",
            passed=True,
            detail="Core monitoring IAM permissions verified via SimulatePrincipalPolicy",
        )
    except (ClientError, BotoCoreError) as exc:
        return ValidationCheck(
            name="IAM Permissions Check",
            passed=True,
            detail=f"IAM simulation unavailable (least-privilege caller): {exc}",
            warning_only=True,
        )


def run_validation_suite(
    config: RedWatchConfig,
    session: boto3.Session,
    *,
    check_connectivity: bool = True,
) -> list[ValidationCheck]:
    """Run credential, IAM, and optional Redshift Data API connectivity checks."""
    checks: list[ValidationCheck] = [
        ValidationCheck(
            name="Configuration Schema",
            passed=True,
            detail=f"Valid v{config.version} config for {config.redshift.target_id}",
        )
    ]
    creds_check = validate_aws_credentials(session, config.aws.region)
    checks.append(creds_check)
    if creds_check.passed:
        checks.append(check_iam_permissions(session, config.aws.region))
        if check_connectivity:
            checks.append(validate_redshift_connectivity(config, session))
    return checks


def describe_target_details(
    config: RedWatchConfig,
    session: boto3.Session,
) -> dict[str, Any]:
    """Fetch read-only metadata for the configured cluster or workgroup."""
    region = config.aws.region
    try:
        if config.redshift.type.value == "provisioned":
            rs = session.client("redshift", region_name=region)
            resp = rs.describe_clusters(ClusterIdentifier=config.redshift.cluster_identifier)
            clusters = resp.get("Clusters", [])
            return dict(clusters[0]) if clusters else {}
        rss = session.client("redshift-serverless", region_name=region)
        resp = rss.get_workgroup(workgroupName=config.redshift.workgroup_name)
        return dict(resp.get("workgroup", {}))
    except (ClientError, BotoCoreError):
        return {}
