"""Core interfaces (ABCs / Protocols) enforcing Dependency Inversion."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from redwatch.core.models import (
    CollectionResult,
    ExportResult,
    HealthCheckResult,
    MetricRecord,
    RedshiftDeploymentType,
    ThresholdViolation,
)


@dataclass(frozen=True)
class QueryExecutionResult:
    """Normalized tabular result returned by RedshiftConnector."""

    statement_id: str
    columns: list[str]
    rows: list[dict[str, Any]]
    total_rows: int = 0
    truncated: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CollectorContext:
    """Runtime execution context injected into every collector."""

    cluster_id: str
    database: str
    region: str
    deployment_type: RedshiftDeploymentType
    environment: str = "production"
    account_id: str | None = None
    settings: dict[str, Any] = field(default_factory=dict)


class RedshiftConnector(ABC):
    """Abstract adapter interface for querying Amazon Redshift."""

    @property
    @abstractmethod
    def deployment_type(self) -> RedshiftDeploymentType:
        """Return the Redshift deployment type served by this connector."""

    @abstractmethod
    def connect(self) -> None:
        """Validate connectivity and prepare session state."""

    @abstractmethod
    def execute_query(
        self,
        sql: str,
        *,
        statement_name: str | None = None,
        timeout_seconds: float | None = None,
    ) -> str:
        """Submit a read-only SQL statement and return its statement ID."""

    @abstractmethod
    def get_query_status(self, statement_id: str) -> dict[str, Any]:
        """Inspect asynchronous statement execution status."""

    @abstractmethod
    def fetch_results(self, statement_id: str) -> QueryExecutionResult:
        """Wait if necessary and fetch paginated results for a statement ID."""

    def run_query(
        self,
        sql: str,
        *,
        statement_name: str | None = None,
        timeout_seconds: float | None = None,
    ) -> QueryExecutionResult:
        """Submit SQL and return its complete paginated results."""
        statement_id = self.execute_query(
            sql,
            statement_name=statement_name,
            timeout_seconds=timeout_seconds,
        )
        return self.fetch_results(statement_id)

    @abstractmethod
    def close(self) -> None:
        """Release any held resources."""


class CloudWatchMetricsReader(ABC):
    """Abstract read-only interface for reading AWS/Redshift CloudWatch metrics."""

    @abstractmethod
    def get_metric_statistics(
        self,
        *,
        namespace: str,
        metric_name: str,
        dimensions: list[dict[str, str]],
        period_seconds: int,
        lookback_minutes: int,
        statistic: str = "Average",
    ) -> list[dict[str, Any]]:
        """Retrieve datapoints for an AWS-vended CloudWatch metric."""


class BaseCollector(ABC):
    """Plugin interface implemented by all RedWatch metric collectors."""

    name: str
    version: str = "1.0.0"
    required_permissions: tuple[str, ...] = ()
    supported_deployment_types: tuple[RedshiftDeploymentType, ...] = (
        RedshiftDeploymentType.PROVISIONED,
        RedshiftDeploymentType.SERVERLESS,
    )

    @abstractmethod
    def validate(self, context: CollectorContext) -> None:
        """Validate collector configuration and target compatibility before collecting."""

    @abstractmethod
    def collect(self, context: CollectorContext) -> list[dict[str, Any]]:
        """Collect raw rows/observations from Redshift or CloudWatch."""

    @abstractmethod
    def transform(
        self,
        raw_data: list[dict[str, Any]],
        context: CollectorContext,
    ) -> list[MetricRecord]:
        """Transform raw observations into validated MetricRecord objects."""

    def health_check(self, context: CollectorContext) -> HealthCheckResult:
        """Check whether the collector can operate in the given context."""
        try:
            self.validate(context)
            return HealthCheckResult(
                component=f"collector:{self.name}",
                healthy=True,
                message="Collector validation succeeded",
            )
        except Exception as exc:
            return HealthCheckResult(
                component=f"collector:{self.name}",
                healthy=False,
                message=str(exc),
            )

    def execute(self, context: CollectorContext) -> CollectionResult:
        """Run validate -> collect -> transform lifecycle (template method)."""
        raise NotImplementedError("Use collector.run(context) or MonitoringEngine")


class BaseExporter(ABC):
    """Strategy interface implemented by all RedWatch metric/record exporters."""

    name: str

    @abstractmethod
    def export(
        self,
        records: Sequence[MetricRecord],
        *,
        violations: Sequence[ThresholdViolation] = (),
        metadata: dict[str, Any] | None = None,
    ) -> ExportResult:
        """Export normalized records to the target sink."""

    @abstractmethod
    def health_check(self) -> HealthCheckResult:
        """Verify exporter readiness."""
