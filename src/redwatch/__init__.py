"""RedWatch: lightweight Python library for Amazon Redshift KPIs and metadata."""

from __future__ import annotations

from redwatch.client import RedWatchClient
from redwatch.connector import QueryResult, RedshiftDataApiConnector
from redwatch.errors import (
    ConfigurationError,
    ConnectorError,
    InsufficientPermissionsError,
    RedWatchError,
    StatementTimeoutError,
    ThrottlingError,
    UnsafeSqlError,
)
from redwatch.kpis import KPI_CATALOG, KpiDefinition, list_kpis, register_kpi
from redwatch.models import (
    AuthMode,
    KpiResult,
    MetricUnit,
    QueryResourceInfo,
    RedshiftDeploymentType,
    RedshiftTarget,
    SlowQueryInfo,
    StorageMetadata,
    TableHealthInfo,
    TableStorageInfo,
    WorkloadSummary,
)
from redwatch.redaction import redact_query_text, redact_secrets
from redwatch.sql_guard import load_sql, validate_read_only_sql

__version__ = "1.0.0"

__all__ = [
    "KPI_CATALOG",
    "AuthMode",
    "ConfigurationError",
    "ConnectorError",
    "InsufficientPermissionsError",
    "KpiDefinition",
    "KpiResult",
    "MetricUnit",
    "QueryResourceInfo",
    "QueryResult",
    "RedWatchClient",
    "RedWatchError",
    "RedshiftDataApiConnector",
    "RedshiftDeploymentType",
    "RedshiftTarget",
    "SlowQueryInfo",
    "StatementTimeoutError",
    "StorageMetadata",
    "TableHealthInfo",
    "TableStorageInfo",
    "ThrottlingError",
    "UnsafeSqlError",
    "WorkloadSummary",
    "__version__",
    "list_kpis",
    "load_sql",
    "redact_query_text",
    "redact_secrets",
    "register_kpi",
    "validate_read_only_sql",
]
