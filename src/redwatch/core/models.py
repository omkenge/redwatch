"""Standard data contracts for RedWatch monitoring records and execution summaries."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator

from redwatch.types import AuthMode, RedshiftDeploymentType

SCHEMA_VERSION = "1.0.0"

__all__ = [
    "SCHEMA_VERSION",
    "AuthMode",
    "CollectionResult",
    "CollectorStatus",
    "EngineRunSummary",
    "ExportResult",
    "HealthCheckResult",
    "MetricRecord",
    "MetricUnit",
    "RecordType",
    "RedshiftDeploymentType",
    "ThresholdViolation",
]


class MetricUnit(StrEnum):
    """Normalized metric units compatible with CloudWatch and analytical sinks."""

    COUNT = "Count"
    SECONDS = "Seconds"
    MILLISECONDS = "Milliseconds"
    BYTES = "Bytes"
    MEGABYTES = "Megabytes"
    GIGABYTES = "Gigabytes"
    PERCENT = "Percent"
    NONE = "None"


class RecordType(StrEnum):
    """Controls export routing to prevent high-cardinality CloudWatch metric explosion."""

    METRIC = "metric"
    DETAIL = "detail"


class CollectorStatus(StrEnum):
    """Health/execution status of a collector run."""

    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    SKIPPED = "skipped"


class MetricRecord(BaseModel):
    """Standard normalized monitoring record emitted by all collectors."""

    schema_version: str = Field(default=SCHEMA_VERSION)
    platform: str = Field(default="redshift")
    deployment_type: RedshiftDeploymentType = Field(default=RedshiftDeploymentType.PROVISIONED)
    account_id: str | None = Field(default=None)
    region: str = Field(default="us-east-1")
    cluster_id: str = Field(min_length=1)
    database: str = Field(min_length=1)
    collector: str = Field(min_length=1)
    metric_name: str = Field(min_length=1)
    metric_value: float
    unit: MetricUnit = Field(default=MetricUnit.NONE)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))
    dimensions: dict[str, str] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    record_type: RecordType = Field(default=RecordType.METRIC)

    @field_validator("timestamp", mode="before")
    @classmethod
    def _ensure_utc_timestamp(cls, value: Any) -> datetime:
        if isinstance(value, str):
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        elif isinstance(value, datetime):
            dt = value
        else:
            raise ValueError(f"Invalid timestamp value: {value!r}")
        if dt.tzinfo is None:
            return dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)

    @field_validator("dimensions")
    @classmethod
    def _validate_dimensions(cls, dims: dict[str, str]) -> dict[str, str]:
        cleaned: dict[str, str] = {}
        for k, v in dims.items():
            key = str(k).strip()
            val = str(v).strip()
            if key and val:
                cleaned[key] = val[:255]
        return cleaned

    def to_contract_dict(self) -> dict[str, Any]:
        """Serialize record using ISO-8601 UTC timestamp."""
        data = self.model_dump(mode="json")
        data["timestamp"] = self.timestamp.astimezone(UTC).isoformat()
        return data


class HealthCheckResult(BaseModel):
    """Result of a collector or exporter health check."""

    component: str
    healthy: bool
    message: str = ""
    details: dict[str, Any] = Field(default_factory=dict)


class CollectionResult(BaseModel):
    """Output returned by a single collector run."""

    collector: str
    status: CollectorStatus
    records: list[MetricRecord] = Field(default_factory=list)
    duration_seconds: float = 0.0
    error_message: str | None = None
    error_code: str | None = None
    warnings: list[str] = Field(default_factory=list)


class ThresholdViolation(BaseModel):
    """Detected threshold breach produced by the processing engine."""

    metric_name: str
    collector: str
    cluster_id: str
    actual_value: float
    threshold_value: float
    unit: MetricUnit
    severity: str = "WARNING"
    message: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ExportResult(BaseModel):
    """Outcome of exporting a processed batch to a single exporter."""

    exporter: str
    success: bool
    exported_count: int = 0
    error_message: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class EngineRunSummary(BaseModel):
    """Complete summary of one MonitoringEngine execution cycle."""

    correlation_id: str
    started_at: datetime
    finished_at: datetime
    cluster_id: str
    deployment_type: RedshiftDeploymentType
    collection_results: list[CollectionResult] = Field(default_factory=list)
    export_results: list[ExportResult] = Field(default_factory=list)
    violations: list[ThresholdViolation] = Field(default_factory=list)
    total_records_collected: int = 0
    total_records_exported: int = 0

    @property
    def has_failures(self) -> bool:
        """True if any collector failed or any exporter failed."""
        collector_fail = any(r.status == CollectorStatus.FAILED for r in self.collection_results)
        exporter_fail = any(not e.success for e in self.export_results)
        return collector_fail or exporter_fail
