"""Versioned Pydantic configuration schema for RedWatch."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from redwatch.types import AuthMode, MetricUnit, RedshiftDeploymentType

CURRENT_CONFIG_VERSION = "1.0"

_SAFE_NAME_RE = r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$"
_SAFE_REDSHIFT_ID_RE = r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$"
_AWS_REGION_RE = r"^[a-z]{2}(-[a-z]+)+-\d+$"
_SECRETS_MANAGER_ARN_RE = r"^arn:aws[a-z-]*:secretsmanager:[a-z0-9-]+:\d{12}:secret:.+$"
_SNS_TOPIC_ARN_RE = r"^arn:aws[a-z-]*:sns:[a-z0-9-]+:\d{12}:.+$"
_S3_BUCKET_RE = r"^[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]$"
_CW_NAMESPACE_RE = r"^[a-zA-Z0-9._/#:-]+$"
_CW_LOG_GROUP_RE = r"^[a-zA-Z0-9._/#-]+$"
_PROM_PREFIX_RE = r"^[a-zA-Z_:][a-zA-Z0-9_:]*$"


class ProjectConfig(BaseModel):
    """Project metadata and logical environment."""

    name: str = Field(default="redwatch", min_length=1, max_length=64, pattern=_SAFE_NAME_RE)
    environment: str = Field(
        default="production", min_length=1, max_length=32, pattern=_SAFE_NAME_RE
    )


class AwsConfig(BaseModel):
    """AWS account, region, and optional local CLI profile settings."""

    region: str = Field(default="us-east-1", min_length=4, pattern=_AWS_REGION_RE)
    profile: str | None = Field(default=None)
    account_id: str | None = Field(default=None, pattern=r"^\d{12}$")


class RedshiftConfig(BaseModel):
    """Amazon Redshift connection settings (never stores raw passwords)."""

    type: RedshiftDeploymentType = Field(default=RedshiftDeploymentType.PROVISIONED)
    cluster_identifier: str | None = Field(default=None, min_length=1, pattern=_SAFE_REDSHIFT_ID_RE)
    workgroup_name: str | None = Field(default=None, min_length=1, pattern=_SAFE_REDSHIFT_ID_RE)
    database: str = Field(default="dev", min_length=1, pattern=_SAFE_REDSHIFT_ID_RE)
    authentication: AuthMode = Field(default=AuthMode.IAM)
    db_user: str | None = Field(default=None, min_length=1, pattern=_SAFE_REDSHIFT_ID_RE)
    secret_arn: str | None = Field(default=None, min_length=20, pattern=_SECRETS_MANAGER_ARN_RE)
    query_timeout_seconds: float = Field(default=60.0, ge=5.0, le=900.0)
    poll_interval_seconds: float = Field(default=0.5, ge=0.1, le=10.0)

    @model_validator(mode="after")
    def _validate_target_identity(self) -> RedshiftConfig:
        if self.type == RedshiftDeploymentType.PROVISIONED and not self.cluster_identifier:
            raise ValueError(
                "redshift.cluster_identifier is required when redshift.type is 'provisioned'"
            )
        if self.type == RedshiftDeploymentType.SERVERLESS and not self.workgroup_name:
            raise ValueError(
                "redshift.workgroup_name is required when redshift.type is 'serverless'"
            )
        if self.authentication == AuthMode.SECRETS_MANAGER and not self.secret_arn:
            raise ValueError(
                "redshift.secret_arn is required when redshift.authentication is 'secrets_manager'"
            )
        if (
            self.type == RedshiftDeploymentType.PROVISIONED
            and self.authentication == AuthMode.IAM
            and not self.db_user
        ):
            # Redshift Data API requires DbUser for IAM auth on Provisioned clusters.
            raise ValueError(
                "redshift.db_user is required for provisioned IAM authentication via Data API"
            )
        return self

    @property
    def target_id(self) -> str:
        """Canonical identifier for the monitored cluster or workgroup."""
        if self.type == RedshiftDeploymentType.PROVISIONED:
            assert self.cluster_identifier is not None
            return self.cluster_identifier
        assert self.workgroup_name is not None
        return self.workgroup_name


class BaseCollectorConfig(BaseModel):
    """Common collector toggle and cadence configuration."""

    enabled: bool = True
    interval_seconds: int = Field(default=300, ge=60, le=86400)


class StorageCollectorConfig(BaseCollectorConfig):
    interval_seconds: int = Field(default=3600, ge=60, le=86400)
    top_n_tables: int = Field(default=25, ge=1, le=200)
    max_schema_dimensions: int = Field(default=50, ge=1, le=250)


class QueryPerformanceCollectorConfig(BaseCollectorConfig):
    interval_seconds: int = Field(default=900, ge=60, le=86400)
    top_n: int = Field(default=30, ge=1, le=100)
    lookback_minutes: int = Field(default=60, ge=5, le=1440)
    redact_literals: bool = True


class QueryResourceCollectorConfig(BaseCollectorConfig):
    interval_seconds: int = Field(default=900, ge=60, le=86400)
    top_n: int = Field(default=30, ge=1, le=100)
    lookback_minutes: int = Field(default=60, ge=5, le=1440)


class ClusterHealthCollectorConfig(BaseCollectorConfig):
    interval_seconds: int = Field(default=300, ge=60, le=86400)
    lookback_minutes: int = Field(default=15, ge=5, le=180)


class WorkloadCollectorConfig(BaseCollectorConfig):
    interval_seconds: int = Field(default=300, ge=60, le=86400)
    lookback_minutes: int = Field(default=15, ge=5, le=180)


class TableHealthCollectorConfig(BaseCollectorConfig):
    interval_seconds: int = Field(default=3600, ge=60, le=86400)
    top_n_tables: int = Field(default=25, ge=1, le=200)


class CustomKpiDefinition(BaseModel):
    """Developer-defined custom read-only SQL KPI emitted by KpiCollector."""

    name: str = Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z][a-zA-Z0-9_]*$")
    sql: str = Field(min_length=6, max_length=4000)
    unit: MetricUnit = Field(default=MetricUnit.NONE)
    audience: str = Field(default="developer", min_length=1, max_length=32, pattern=_SAFE_NAME_RE)
    description: str = Field(default="", max_length=256)

    @field_validator("sql")
    @classmethod
    def _validate_custom_kpi_sql(cls, value: str) -> str:
        from redwatch.connectors.sql_loader import validate_read_only_sql
        from redwatch.utils.errors import CollectorError

        try:
            rendered = value.format(
                lookback_minutes=60,
                sla_seconds=30,
                high_scan_mb_threshold=100,
            )
            validate_read_only_sql(rendered)
        except KeyError as exc:
            raise ValueError(f"Unsupported placeholder {exc} in custom KPI SQL") from exc
        except CollectorError as exc:
            raise ValueError(str(exc)) from exc
        return value.strip()


class KpiCollectorConfig(BaseCollectorConfig):
    """Configurable VP, Data Engineering, DBA, FinOps, and custom SQL KPIs."""

    interval_seconds: int = Field(default=900, ge=60, le=86400)
    lookback_minutes: int = Field(default=60, ge=5, le=1440)
    sla_seconds: float = Field(default=30.0, ge=1.0, le=3600.0)
    high_scan_mb_threshold: float = Field(default=100.0, ge=1.0, le=1048576.0)
    cost_per_tb_scanned_usd: float = Field(default=5.0, ge=0.0, le=1000.0)
    enabled_kpis: list[str] = Field(default_factory=list)
    custom_kpis: list[CustomKpiDefinition] = Field(default_factory=list)

    @field_validator("enabled_kpis")
    @classmethod
    def _validate_kpi_names(cls, values: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in values:
            name = item.strip()
            if name:
                cleaned.append(name)
        return cleaned


class CollectorsConfig(BaseModel):
    """Collector-specific enablement and interval settings."""

    storage: StorageCollectorConfig = Field(default_factory=StorageCollectorConfig)
    query_performance: QueryPerformanceCollectorConfig = Field(
        default_factory=QueryPerformanceCollectorConfig
    )
    query_resource: QueryResourceCollectorConfig = Field(
        default_factory=QueryResourceCollectorConfig
    )
    cluster_health: ClusterHealthCollectorConfig = Field(
        default_factory=ClusterHealthCollectorConfig
    )
    workload: WorkloadCollectorConfig = Field(default_factory=WorkloadCollectorConfig)
    table_health: TableHealthCollectorConfig = Field(default_factory=TableHealthCollectorConfig)
    kpi: KpiCollectorConfig = Field(default_factory=KpiCollectorConfig)

    def enabled_names(self) -> list[str]:
        """Return enabled collector names in deterministic execution order."""
        order = (
            "storage",
            "query_performance",
            "query_resource",
            "cluster_health",
            "workload",
            "table_health",
            "kpi",
        )
        return [name for name in order if getattr(self, name).enabled]


class CloudWatchExporterConfig(BaseModel):
    """CloudWatch Metrics & Logs export settings."""

    enabled: bool = True
    namespace: str = Field(
        default="RedWatch/Redshift", min_length=1, max_length=255, pattern=_CW_NAMESPACE_RE
    )
    log_group_name: str = Field(
        default="/redwatch/redshift/details", min_length=1, max_length=512, pattern=_CW_LOG_GROUP_RE
    )
    publish_detail_logs: bool = True
    max_schema_dimensions: int = Field(default=50, ge=1, le=250)


class S3ExporterConfig(BaseModel):
    """Amazon S3 historical Parquet export settings."""

    enabled: bool = False
    bucket: str | None = Field(default=None, min_length=3, max_length=63, pattern=_S3_BUCKET_RE)
    prefix: str = Field(default="")
    kms_key_id: str | None = Field(default=None)
    retention_days: int = Field(default=90, ge=1, le=3650)

    @field_validator("prefix")
    @classmethod
    def _validate_prefix(cls, value: str) -> str:
        if ".." in value.split("/") or "\\" in value:
            raise ValueError("exporters.s3.prefix must not contain path traversal sequences")
        return value

    @model_validator(mode="after")
    def _validate_bucket_when_enabled(self) -> S3ExporterConfig:
        if self.enabled and not self.bucket:
            raise ValueError("exporters.s3.bucket is required when exporters.s3.enabled is true")
        return self


class PrometheusExporterConfig(BaseModel):
    """Prometheus scrape / exposition settings."""

    enabled: bool = False
    port: int = Field(default=9108, ge=1024, le=65535)
    bind_address: str = Field(default="127.0.0.1")
    metric_prefix: str = Field(default="redwatch_redshift", pattern=_PROM_PREFIX_RE)


class ExportersConfig(BaseModel):
    """All configured exporters."""

    cloudwatch: CloudWatchExporterConfig = Field(default_factory=CloudWatchExporterConfig)
    s3: S3ExporterConfig = Field(default_factory=S3ExporterConfig)
    prometheus: PrometheusExporterConfig = Field(default_factory=PrometheusExporterConfig)


class DashboardConfig(BaseModel):
    """CloudWatch / Grafana dashboard options."""

    enabled: bool = True
    name: str = Field(default="RedWatch-Redshift-360", min_length=1, max_length=255)


class AlertsConfig(BaseModel):
    """Alerting thresholds and SNS notification options."""

    enabled: bool = True
    sns_topic_arn: str | None = Field(default=None, pattern=_SNS_TOPIC_ARN_RE)
    notification_email: str | None = Field(default=None)
    cpu_threshold: float = Field(default=80.0, ge=1.0, le=100.0)
    storage_threshold: float = Field(default=85.0, ge=1.0, le=100.0)
    query_duration_seconds: float = Field(default=300.0, ge=1.0, le=86400.0)
    failed_queries_threshold: int = Field(default=5, ge=1, le=10000)
    disk_spill_mb_threshold: float = Field(default=1024.0, ge=1.0)
    storage_growth_pct_threshold: float = Field(default=20.0, ge=1.0, le=500.0)


class RuntimeConfig(BaseModel):
    """Execution reliability and concurrency settings."""

    max_workers: int = Field(default=3, ge=1, le=10)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    json_logs: bool = True


class RedWatchConfig(BaseModel):
    """Root configuration model for RedWatch."""

    version: str = Field(default=CURRENT_CONFIG_VERSION)
    project: ProjectConfig = Field(default_factory=ProjectConfig)
    aws: AwsConfig = Field(default_factory=AwsConfig)
    redshift: RedshiftConfig
    collectors: CollectorsConfig = Field(default_factory=CollectorsConfig)
    exporters: ExportersConfig = Field(default_factory=ExportersConfig)
    dashboard: DashboardConfig = Field(default_factory=DashboardConfig)
    alerts: AlertsConfig = Field(default_factory=AlertsConfig)
    runtime: RuntimeConfig = Field(default_factory=RuntimeConfig)
