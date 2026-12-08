"""Unified structured result wrappers with JSON, dict, and optional DataFrame export."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from redwatch.core.models import (
    BlockingChain,
    Finding,
    HealthScore,
    LockRecord,
    MaintenanceAction,
    QueryExecutionStats,
    QueryRecord,
    RootCauseHypothesis,
    StorageSummary,
    TableInfo,
    WorkloadSummary,
)


class BaseReport(BaseModel):
    """Unified structured result returned by Redwatch analysis and inspection APIs."""

    summary: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    findings: list[Finding] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)
    health_score: HealthScore | None = None
    root_causes: list[RootCauseHypothesis] = Field(default_factory=list)
    collected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict[str, Any]:
        """Serialize report to a JSON-compatible Python dictionary."""
        return self.model_dump(mode="json")

    def to_json(self, *, indent: int = 2) -> str:
        """Serialize report to a formatted JSON string."""
        return self.model_dump_json(indent=indent)

    def to_dataframe(self) -> Any:
        """Convert findings into a pandas DataFrame (requires optional 'pandas' extra)."""
        from redwatch.exporters.pandas import findings_to_dataframe

        return findings_to_dataframe(self.findings)


class QueryAnalysisResult(BaseReport):
    """Deep query performance analysis report."""

    query: QueryRecord | None = None
    execution_metrics: QueryExecutionStats | None = None
    performance_issues: list[Finding] = Field(default_factory=list)


class TableInspectionResult(BaseReport):
    """One-call deep table health inspection report."""

    schema_name: str
    table_name: str
    depth: str = "deep"
    table_info: TableInfo | None = None


class ClusterInspectionResult(BaseReport):
    """Cluster-level infrastructure and health inspection report."""

    target_id: str


class WorkloadAnalysisResult(BaseReport):
    """Workload management & concurrency analysis report."""

    workload: WorkloadSummary | None = None


class StorageInspectionResult(BaseReport):
    """Storage distribution & growth inspection report."""

    storage: StorageSummary | None = None


class QueryComparisonResult(BaseModel):
    """Historical query performance baseline comparison result."""

    query_id: int
    template_fingerprint: str = ""
    current_window: str
    baseline_window: str
    current_avg_seconds: float | None = None
    baseline_avg_seconds: float | None = None
    regression_ratio: float | None = None
    regressed: bool = False
    sample_count_current: int = 0
    sample_count_baseline: int = 0
    summary: str
    collected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")

    def to_json(self, *, indent: int = 2) -> str:
        return self.model_dump_json(indent=indent)


class BlockingAnalysisResult(BaseReport):
    """Structured blocking-lock and session contention diagnostic result."""

    locks: list[LockRecord] = Field(default_factory=list)
    chains: list[BlockingChain] = Field(default_factory=list)


class MaintenancePlanResult(BaseReport):
    """Read-only VACUUM / ANALYZE / schema optimization advisor report."""

    actions: list[MaintenanceAction] = Field(default_factory=list)
