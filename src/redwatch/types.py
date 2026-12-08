"""Zero-dependency shared domain enumerations for RedWatch."""

from __future__ import annotations

from enum import StrEnum


class RedshiftDeploymentType(StrEnum):
    """Supported Amazon Redshift deployment architectures."""

    PROVISIONED = "provisioned"
    SERVERLESS = "serverless"


class AuthMode(StrEnum):
    """Supported Redshift authentication modes."""

    IAM = "iam"
    SECRETS_MANAGER = "secrets_manager"
