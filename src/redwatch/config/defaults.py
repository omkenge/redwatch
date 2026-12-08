"""Default configuration helpers for RedWatch."""

from __future__ import annotations

from redwatch.config.loader import dump_config_yaml
from redwatch.config.schema import (
    AwsConfig,
    ProjectConfig,
    RedshiftConfig,
    RedWatchConfig,
)
from redwatch.types import AuthMode, RedshiftDeploymentType


def build_default_config(
    *,
    region: str = "us-east-1",
    deployment_type: RedshiftDeploymentType = RedshiftDeploymentType.PROVISIONED,
    target_id: str = "analytics-cluster",
    database: str = "dev",
    db_user: str | None = "redwatch_monitor",
    secret_arn: str | None = None,
    authentication: AuthMode = AuthMode.IAM,
    environment: str = "production",
) -> RedWatchConfig:
    """Create a valid default RedWatchConfig for interactive init or examples."""
    redshift_kwargs: dict[str, object] = {
        "type": deployment_type,
        "database": database,
        "authentication": authentication,
        "secret_arn": secret_arn,
    }
    if deployment_type == RedshiftDeploymentType.PROVISIONED:
        redshift_kwargs["cluster_identifier"] = target_id
        redshift_kwargs["db_user"] = db_user
    else:
        redshift_kwargs["workgroup_name"] = target_id

    return RedWatchConfig(
        project=ProjectConfig(name="redwatch", environment=environment),
        aws=AwsConfig(region=region),
        redshift=RedshiftConfig.model_validate(redshift_kwargs),
    )


def default_example_yaml() -> str:
    """Render default example YAML string."""
    return dump_config_yaml(build_default_config())
