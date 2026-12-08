"""Data models returned by the RedWatch Redshift metadata & KPI library."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class RedshiftDeploymentType(StrEnum):
    """Supported Amazon Redshift deployment architectures."""

    PROVISIONED = "provisioned"
    SERVERLESS = "serverless"


class AuthMode(StrEnum):
    """Supported Redshift Data API authentication modes."""

    IAM = "iam"
    SECRETS_MANAGER = "secrets_manager"


class MetricUnit(StrEnum):
    """Standard metric units."""

    COUNT = "Count"
    SECONDS = "Seconds"
    BYTES = "Bytes"
    MEGABYTES = "Megabytes"
    GIGABYTES = "Gigabytes"
    PERCENT = "Percent"
    NONE = "None"


_SAFE_ID_RE = r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$"
_AWS_REGION_RE = r"^[a-z]{2}(-[a-z]+)+-\d+$"
_SECRETS_ARN_RE = r"^arn:aws[a-z-]*:secretsmanager:[a-z0-9-]+:\d{12}:secret:.+$"


class RedshiftTarget(BaseModel):
    """Connection target for Redshift Data API (no passwords stored)."""

    deployment_type: RedshiftDeploymentType
    region: str = Field(default="us-east-1", pattern=_AWS_REGION_RE)
    database: str = Field(default="dev", min_length=1, pattern=_SAFE_ID_RE)
    cluster_identifier: str | None = Field(default=None, min_length=1, pattern=_SAFE_ID_RE)
    workgroup_name: str | None = Field(default=None, min_length=1, pattern=_SAFE_ID_RE)
    authentication: AuthMode = Field(default=AuthMode.IAM)
    db_user: str | None = Field(default=None, min_length=1, pattern=_SAFE_ID_RE)
    secret_arn: str | None = Field(default=None, min_length=20, pattern=_SECRETS_ARN_RE)
    query_timeout_seconds: float = Field(default=60.0, ge=5.0, le=900.0)
    poll_interval_seconds: float = Field(default=0.5, ge=0.1, le=10.0)

    @model_validator(mode="after")
    def _validate_target(self) -> RedshiftTarget:
        if (
            self.deployment_type == RedshiftDeploymentType.PROVISIONED
            and not self.cluster_identifier
        ):
            raise ValueError("cluster_identifier is required for provisioned Redshift")
        if self.deployment_type == RedshiftDeploymentType.SERVERLESS and not self.workgroup_name:
            raise ValueError("workgroup_name is required for serverless Redshift")
        if self.authentication == AuthMode.SECRETS_MANAGER and not self.secret_arn:
            raise ValueError("secret_arn is required when authentication='secrets_manager'")
        if (
            self.deployment_type == RedshiftDeploymentType.PROVISIONED
            and self.authentication == AuthMode.IAM
            and not self.db_user
        ):
            raise ValueError("db_user is required for provisioned IAM auth via Data API")
        return self

    @property
    def target_id(self) -> str:
        """Cluster identifier (provisioned) or workgroup name (serverless)."""
        if self.deployment_type == RedshiftDeploymentType.PROVISIONED:
            assert self.cluster_identifier is not None
            return self.cluster_identifier
        assert self.workgroup_name is not None
        return self.workgroup_name


class KpiResult(BaseModel):
    """Computed value and metadata for a single Redshift KPI."""

    name: str
    value: float
    unit: MetricUnit = MetricUnit.NONE
    audience: tuple[str, ...] = ("developer",)
    description: str = ""
    source: str = "builtin"
    collected_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class TableStorageInfo(BaseModel):
    """Per-table storage metadata from svv_table_info."""

    database: str
    schema_name: str
    table_name: str
    table_id: int | None = None
    size_mb: float
    size_gb: float
    row_count: int
    pct_used: float


class StorageMetadata(BaseModel):
    """Cluster storage summary across database, schemas, and top tables."""

    total_storage_gb: float
    total_row_count: int
    table_count: int
    schema_storage_gb: dict[str, float]
    tables: list[TableStorageInfo]


class TableHealthInfo(BaseModel):
    """Table maintenance metadata (unsorted %, stale stats, skew)."""

    database: str
    schema_name: str
    table_name: str
    size_mb: float
    unsorted_pct: float
    stats_off_pct: float
    skew_rows: float
    diststyle: str
    sortkey1: str
    needs_vacuum: bool
    needs_analyze: bool


class SlowQueryInfo(BaseModel):
    """Slow query metadata from sys_query_history (query text redacted by default)."""

    query_id: str
    database_name: str
    user_id: Any = None
    query_type: str
    status: str
    execution_seconds: float
    queue_seconds: float
    elapsed_seconds: float
    returned_rows: int
    returned_bytes: int
    query_text: str


class QueryResourceInfo(BaseModel):
    """Per-query scan and disk spill metadata from sys_query_history + sys_query_detail."""

    query_id: str
    database_name: str
    user_id: Any = None
    query_type: str
    status: str
    scan_mb: float
    spill_mb: float
    blocks_read: float
    blocks_write: float
    is_diskbased: bool


class WorkloadSummary(BaseModel):
    """Concurrency, queue wait, failure, and throughput summary."""

    active_queries: int
    queued_queries: int
    completed_queries: int
    failed_queries: int
    cancelled_queries: int
    total_queries: int
    throughput_per_min: float
    failure_rate_pct: float
    avg_queue_seconds: float
