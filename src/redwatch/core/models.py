"""Typed Pydantic domain models for Redwatch Redshift observability."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from redwatch.config import DeploymentType


class Severity(str, Enum):
    """Finding and diagnostic severity levels."""

    INFO = "INFO"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ClusterInfo(BaseModel):
    """Amazon Redshift Provisioned cluster or Serverless workgroup metadata."""

    target_id: str
    deployment_type: DeploymentType
    region: str
    database: str
    status: str = "unknown"
    node_type: str | None = None
    number_of_nodes: int | None = None
    endpoint_address: str | None = None
    endpoint_port: int | None = None
    base_capacity_rpus: int | None = None
    max_capacity_rpus: int | None = None
    encrypted: bool | None = None
    publicly_accessible: bool | None = None
    cluster_version: str | None = None


class CloudWatchMetricSeries(BaseModel):
    """Time-series datapoints from AWS CloudWatch."""

    metric_name: str
    namespace: str
    unit: str = "None"
    latest_value: float | None = None
    average_value: float | None = None
    maximum_value: float | None = None
    datapoints: list[dict[str, Any]] = Field(default_factory=list)


class ClusterMetrics(BaseModel):
    """Infrastructure metrics collected from CloudWatch and Redshift APIs."""

    target_id: str
    deployment_type: DeploymentType
    hours: int
    period_seconds: int
    cpu_utilization_pct: float | None = None
    database_connections: float | None = None
    percentage_disk_space_used: float | None = None
    read_iops: float | None = None
    write_iops: float | None = None
    read_throughput_bps: float | None = None
    write_throughput_bps: float | None = None
    network_receive_bps: float | None = None
    network_transmit_bps: float | None = None
    health_status: float | None = None
    compute_capacity_rpus: float | None = None
    queries_running: float | None = None
    queries_queued: float | None = None
    series: dict[str, CloudWatchMetricSeries] = Field(default_factory=dict)
    unsupported_metrics: list[str] = Field(default_factory=list)
    collected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class QueryRecord(BaseModel):
    """Normalized Redshift query execution metadata."""

    query_id: int
    query_text: str = ""
    query_fingerprint: str = ""
    query_type: str = "UNKNOWN"
    user_id: int | None = None
    user_name: str | None = None
    database_name: str = ""
    session_id: int | None = None
    transaction_id: int | None = None
    status: str = "unknown"
    start_time: datetime | None = None
    end_time: datetime | None = None
    execution_seconds: float = 0.0
    queue_seconds: float = 0.0
    planning_seconds: float | None = None
    elapsed_seconds: float = 0.0
    returned_rows: int = 0
    returned_bytes: int = 0
    scanned_rows: int | None = None
    scanned_bytes: int | None = None
    cpu_time_seconds: float | None = None
    is_disk_based: bool = False
    spill_mb: float = 0.0
    service_class: int | None = None
    error_message: str | None = None
    source_view: str = "sys_query_history"


class QueryDetailStep(BaseModel):
    """Step-level execution detail from SYS_QUERY_DETAIL / SVL_QUERY_REPORT."""

    query_id: int
    step_name: str = ""
    segment_id: int | None = None
    step_id: int | None = None
    duration_seconds: float = 0.0
    input_bytes: int = 0
    output_bytes: int = 0
    input_rows: int = 0
    output_rows: int = 0
    blocks_read: int = 0
    blocks_write: int = 0
    spilled_local_blocks: int = 0
    spilled_remote_blocks: int = 0
    is_disk_based: bool = False
    workmem_bytes: int | None = None


class QueryExecutionStats(BaseModel):
    """Aggregated resource and execution statistics for a single query."""

    query_id: int
    total_steps: int = 0
    total_input_mb: float = 0.0
    total_output_mb: float = 0.0
    total_spill_mb: float = 0.0
    total_blocks_read: int = 0
    total_blocks_write: int = 0
    max_step_duration_seconds: float = 0.0
    has_disk_spill: bool = False
    steps: list[QueryDetailStep] = Field(default_factory=list)
    explain_plan: list[str] = Field(default_factory=list)


class TableInfo(BaseModel):
    """Table statistics and physical layout metadata."""

    schema_name: str
    table_name: str
    table_id: int | None = None
    table_type: str = "BASE TABLE"
    size_mb: float = 0.0
    row_count: int = 0
    pct_used: float = 0.0
    diststyle: str = "UNKNOWN"
    distkey: str | None = None
    sortkey1: str | None = None
    sortkey_num: int = 0
    unsorted_pct: float | None = None
    stats_off_pct: float | None = None
    skew_rows: float | None = None
    skew_sortkey1: float | None = None
    vacuum_sort_benefit_pct: float | None = None
    encoded: str | None = None
    created_at: datetime | None = None


class TableColumnInfo(BaseModel):
    """Column metadata from SVV_COLUMNS."""

    schema_name: str
    table_name: str
    column_name: str
    ordinal_position: int = 0
    data_type: str = ""
    is_nullable: bool = True
    column_default: str | None = None
    encoding: str | None = None


class TableSkewInfo(BaseModel):
    """Slice-level or SVV_TABLE_INFO skew metrics for a table."""

    schema_name: str
    table_name: str
    diststyle: str = "UNKNOWN"
    skew_rows: float | None = None
    skew_sortkey1: float | None = None
    min_slice_mb: float | None = None
    max_slice_mb: float | None = None
    avg_slice_mb: float | None = None
    slice_skew_ratio: float | None = None


class TableSortInfo(BaseModel):
    """Sort key and vacuum-related metadata for a table."""

    schema_name: str
    table_name: str
    sortkey1: str | None = None
    sortkey_num: int = 0
    unsorted_pct: float | None = None
    stats_off_pct: float | None = None
    vacuum_sort_benefit_pct: float | None = None


class StorageSummary(BaseModel):
    """Cluster/database storage usage overview."""

    total_size_mb: float = 0.0
    total_size_gb: float = 0.0
    total_rows: int = 0
    table_count: int = 0
    schema_count: int = 0
    by_schema_mb: dict[str, float] = Field(default_factory=dict)
    by_database_mb: dict[str, float] = Field(default_factory=dict)
    largest_tables: list[TableInfo] = Field(default_factory=list)
    collected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class WlmQueueStat(BaseModel):
    """Workload management queue/service-class statistics."""

    service_class: int | str = "default"
    query_count: int = 0
    completed_count: int = 0
    failed_count: int = 0
    avg_execution_seconds: float = 0.0
    avg_queue_seconds: float = 0.0
    max_queue_seconds: float = 0.0


class WorkloadSummary(BaseModel):
    """Overall Redshift workload and concurrency summary."""

    deployment_type: DeploymentType
    hours: int
    total_queries: int = 0
    running_queries: int = 0
    queued_queries: int = 0
    completed_queries: int = 0
    failed_queries: int = 0
    cancelled_queries: int = 0
    failure_rate_pct: float = 0.0
    avg_execution_seconds: float = 0.0
    p95_execution_seconds: float = 0.0
    avg_queue_seconds: float = 0.0
    max_queue_seconds: float = 0.0
    queues: list[WlmQueueStat] = Field(default_factory=list)
    collected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class Finding(BaseModel):
    """Structured diagnostic finding backed by concrete observed evidence."""

    rule_id: str
    rule_name: str
    category: str
    severity: Severity
    title: str
    description: str
    observed_value: Any = None
    threshold_value: Any = None
    evidence: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    recommendation: str = ""
    affected_resource: str = ""
    detected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class HealthFactor(BaseModel):
    """Explainable factor contributing to a Redshift health score."""

    factor: str
    score: float = Field(ge=0.0, le=100.0)
    weight: float = Field(ge=0.0, le=1.0)
    detail: str


class HealthScore(BaseModel):
    """Composite explainable health score (0-100) with contributing factors."""

    overall_score: float = Field(ge=0.0, le=100.0)
    status: str
    factors: list[HealthFactor] = Field(default_factory=list)


class RootCauseHypothesis(BaseModel):
    """Deterministic cross-signal root-cause correlation hypothesis."""

    hypothesis: str
    confidence: float = Field(ge=0.0, le=1.0)
    supporting_metrics: dict[str, Any] = Field(default_factory=dict)
    related_query_ids: list[int] = Field(default_factory=list)
    related_tables: list[str] = Field(default_factory=list)
    recommended_investigation: list[str] = Field(default_factory=list)


class SessionRecord(BaseModel):
    """Active or recent Redshift session metadata."""

    session_id: int | None = None
    process_id: int | None = None
    user_id: int | None = None
    user_name: str = ""
    database_name: str = ""
    status: str = ""
    start_time: datetime | None = None
    remotehost: str | None = None
    source: str = "sys_session_history"


class LockRecord(BaseModel):
    """Transaction lock or lock-wait entry from SVV_TRANSACTIONS / STV_LOCKS."""

    pid: int
    transaction_id: int | None = None
    relation_id: int | None = None
    schema_name: str = ""
    table_name: str = ""
    lock_mode: str = ""
    granted: bool = True
    lock_status: str = ""
    user_name: str = ""
    session_id: int | None = None
    blocking_pid: int | None = None


class BlockingChain(BaseModel):
    """Waiter -> blocker relationship between two active Redshift sessions."""

    waiter_pid: int
    blocker_pid: int
    waiter_user: str = ""
    blocker_user: str = ""
    table_name: str = ""
    lock_mode: str = ""
    summary: str


class AlertEventRecord(BaseModel):
    """Query planner / execution alert from STL_ALERT_EVENT_LOG."""

    query_id: int
    event: str
    solution: str = ""
    event_time: datetime | None = None
    slice_count: int = 1


class LoadErrorRecord(BaseModel):
    """COPY / ingestion error from STL_LOAD_ERRORS or SYS_LOAD_ERROR_DETAIL."""

    query_id: int
    table_name: str = ""
    filename: str = ""
    line_number: int | None = None
    colname: str = ""
    err_code: int | None = None
    err_reason: str = ""
    starttime: datetime | None = None


class MaintenanceAction(BaseModel):
    """Read-only maintenance recommendation (never executed automatically)."""

    schema_name: str
    table_name: str
    action_type: str
    priority: str
    reason: str
    suggested_sql: str


class DatabaseSummary(BaseModel):
    """Database and schema inventory item."""

    database_name: str
    database_owner: str = ""
    database_type: str = ""


class ExternalTableInfo(BaseModel):
    """Redshift Spectrum / external table descriptor from SVV_EXTERNAL_TABLES."""

    schema_name: str
    table_name: str
    location: str = ""
    input_format: str = ""
    serialization_lib: str = ""


class UserWorkloadStat(BaseModel):
    """Per-user and database query resource consumption rollup."""

    user_id: int | None = None
    database_name: str = ""
    query_count: int = 0
    failed_count: int = 0
    avg_execution_seconds: float = 0.0
    max_execution_seconds: float = 0.0
    total_scanned_mb: float = 0.0
    total_spill_mb: float = 0.0
