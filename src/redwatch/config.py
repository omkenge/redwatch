"""Configuration models for Redwatch connections, retries, caching, and rules."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, SecretStr, model_validator


class DeploymentType(str, Enum):
    """Redshift deployment modes."""

    PROVISIONED = "provisioned"
    SERVERLESS = "serverless"


class AuthMethod(str, Enum):
    """Supported authentication methods for Redwatch."""

    PASSWORD = "password"  # noqa: S105
    IAM = "iam"
    SECRETS_MANAGER = "secrets_manager"


class TransportMode(str, Enum):
    """Underlying query transport mechanism."""

    DATA_API = "data_api"
    DIRECT = "direct"


class RetryConfig(BaseModel):
    """Exponential backoff retry policy."""

    max_attempts: int = Field(default=4, ge=1, le=10)
    base_delay_seconds: float = Field(default=0.5, ge=0.05, le=10.0)
    max_delay_seconds: float = Field(default=10.0, ge=0.5, le=60.0)


class RuleThresholdConfig(BaseModel):
    """Configurable threshold and enablement settings for an intelligence rule."""

    enabled: bool = True
    threshold_seconds: float | None = Field(default=None, gt=0)
    threshold_percent: float | None = Field(default=None, gt=0)
    threshold_mb: float | None = Field(default=None, gt=0)
    threshold_ratio: float | None = Field(default=None, gt=0)
    threshold_count: int | None = Field(default=None, ge=1)
    multiplier: float | None = Field(default=None, gt=1.0)


def default_rules_config() -> dict[str, RuleThresholdConfig]:
    """Return default configurations for all 12 built-in Redwatch intelligence rules."""
    return {
        "slow_query": RuleThresholdConfig(enabled=True, threshold_seconds=60.0),
        "query_regression": RuleThresholdConfig(enabled=True, multiplier=1.5),
        "high_scan_volume": RuleThresholdConfig(enabled=True, threshold_mb=5120.0),
        "disk_spill": RuleThresholdConfig(enabled=True, threshold_mb=100.0),
        "table_skew": RuleThresholdConfig(enabled=True, threshold_ratio=4.0),
        "table_unsorted": RuleThresholdConfig(enabled=True, threshold_percent=20.0),
        "stale_statistics": RuleThresholdConfig(enabled=True, threshold_percent=10.0),
        "high_cpu": RuleThresholdConfig(enabled=True, threshold_percent=85.0),
        "storage_pressure": RuleThresholdConfig(enabled=True, threshold_percent=85.0),
        "workload_queueing": RuleThresholdConfig(enabled=True, threshold_seconds=10.0),
        "table_growth_anomaly": RuleThresholdConfig(enabled=True, threshold_percent=25.0),
        "query_failure_spike": RuleThresholdConfig(enabled=True, threshold_percent=10.0),
    }


class RedwatchConfig(BaseModel):
    """Root SDK configuration validated at RedshiftWatch initialization."""

    deployment_type: DeploymentType = DeploymentType.PROVISIONED
    auth: AuthMethod = AuthMethod.IAM
    transport: TransportMode = TransportMode.DATA_API

    # Direct host/port connection fields
    host: str | None = None
    port: int = Field(default=5439, ge=1, le=65535)
    user: str | None = None
    password: SecretStr | None = None

    # AWS / Data API / IAM fields
    cluster_identifier: str | None = None
    workgroup_name: str | None = None
    database: str = Field(default="dev", min_length=1)
    db_user: str | None = None
    region: str = Field(default="us-east-1", min_length=4)
    profile: str | None = None
    assume_role_arn: str | None = None
    assume_role_external_id: str | None = None
    secret_arn: str | None = None

    # Safety, performance & caching
    read_only: bool = True
    query_timeout_seconds: float = Field(default=60.0, ge=5.0, le=900.0)
    poll_interval_seconds: float = Field(default=0.5, ge=0.05, le=10.0)
    max_concurrency: int = Field(default=4, ge=1, le=16)
    cache_ttl_seconds: float = Field(default=30.0, ge=0.0, le=3600.0)
    redact_sql_literals: bool = True
    retry: RetryConfig = Field(default_factory=RetryConfig)

    # Optional history store DSN (e.g. "memory://", "sqlite:///redshift.db", "postgresql://...")
    history_store: str | None = None

    # Configurable intelligence rules
    rules: dict[str, RuleThresholdConfig] = Field(default_factory=default_rules_config)

    @model_validator(mode="after")
    def _validate_connection_settings(self) -> RedwatchConfig:
        if self.auth == AuthMethod.PASSWORD:
            if not self.host or not self.user or self.password is None:
                raise ValueError(
                    "host, user, and password are required when using password authentication"
                )
            self.transport = TransportMode.DIRECT
        elif self.auth == AuthMethod.SECRETS_MANAGER:
            if not self.secret_arn:
                raise ValueError("secret_arn is required when auth='secrets_manager'")
            if self.deployment_type == DeploymentType.PROVISIONED and not self.cluster_identifier:
                raise ValueError(
                    "cluster_identifier is required for provisioned Secrets Manager auth"
                )
            if self.deployment_type == DeploymentType.SERVERLESS and not self.workgroup_name:
                raise ValueError("workgroup_name is required for serverless Secrets Manager auth")
        else:
            if self.host and not self.cluster_identifier and not self.workgroup_name:
                # Allow direct IAM or host-derived connection if host is provided
                pass
            elif (
                self.deployment_type == DeploymentType.PROVISIONED
                and not self.cluster_identifier
                and not self.host
            ):
                raise ValueError(
                    "cluster_identifier (or host) is required for provisioned IAM auth"
                )
            elif (
                self.deployment_type == DeploymentType.SERVERLESS
                and not self.workgroup_name
                and not self.host
            ):
                raise ValueError("workgroup_name (or host) is required for serverless IAM auth")
        return self

    def apply_rule_overrides(self, overrides: dict[str, dict[str, Any]]) -> None:
        """Merge user-supplied rule threshold overrides into config.rules."""
        for rule_id, cfg_dict in overrides.items():
            key = rule_id.strip().lower()
            existing = self.rules.get(key)
            if existing is not None:
                self.rules[key] = existing.model_copy(update=cfg_dict)
            else:
                self.rules[key] = RuleThresholdConfig.model_validate(cfg_dict)
