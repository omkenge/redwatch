"""Domain-grouped namespace accessors for fast SDK discovery on RedshiftWatch."""

from __future__ import annotations

import builtins
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from redwatch.client import RedshiftWatch
    from redwatch.core.models import (
        AlertEventRecord,
        ClusterInfo,
        ClusterMetrics,
        DatabaseSummary,
        ExternalTableInfo,
        LoadErrorRecord,
        LockRecord,
        QueryDetailStep,
        QueryExecutionStats,
        QueryRecord,
        SessionRecord,
        StorageSummary,
        TableColumnInfo,
        TableInfo,
        TableSkewInfo,
        TableSortInfo,
        UserWorkloadStat,
        WlmQueueStat,
        WorkloadSummary,
    )
    from redwatch.core.results import (
        BaseReport,
        BlockingAnalysisResult,
        ClusterInspectionResult,
        MaintenancePlanResult,
        QueryAnalysisResult,
        QueryComparisonResult,
        StorageInspectionResult,
        TableInspectionResult,
        WorkloadAnalysisResult,
    )
    from redwatch.intelligence import Rule


class _BaseNamespace:
    def __init__(self, watch: RedshiftWatch) -> None:
        self._rw = watch


class ClusterNamespace(_BaseNamespace):
    """Cluster info, CloudWatch infrastructure metrics, and health inspection."""

    def info(self) -> ClusterInfo:
        return self._rw.get_cluster_info()

    def metrics(self, *, hours: int = 24, period: int = 300) -> ClusterMetrics:
        return self._rw.get_cluster_metrics(hours=hours, period=period)

    def cpu(self, *, hours: int = 24, period: int = 300) -> Any:
        return self._rw.get_cpu_utilization(hours=hours, period=period)

    def storage(self, *, hours: int = 24, period: int = 300) -> Any:
        return self._rw.get_storage_utilization(hours=hours, period=period)

    def connections(self, *, hours: int = 24, period: int = 300) -> Any:
        return self._rw.get_connection_metrics(hours=hours, period=period)

    def serverless(self, *, hours: int = 24, period: int = 300) -> ClusterMetrics:
        return self._rw.get_serverless_metrics(hours=hours, period=period)

    def inspect(self, *, hours: int = 24, period: int = 300) -> ClusterInspectionResult:
        return self._rw.inspect_cluster(hours=hours, period=period)


class QueriesNamespace(_BaseNamespace):
    """Query history, slow/failed/running filters, step details, and regression analysis."""

    def history(
        self,
        *,
        hours: int = 24,
        limit: int = 200,
        user_id: int | None = None,
        database: str | None = None,
        query_type: str | None = None,
        status: str | None = None,
        min_duration_seconds: float | None = None,
    ) -> list[QueryRecord]:
        return self._rw.get_query_history(
            hours=hours,
            limit=limit,
            user_id=user_id,
            database=database,
            query_type=query_type,
            status=status,
            min_duration_seconds=min_duration_seconds,
        )

    def slow(
        self, *, hours: int = 24, threshold_seconds: float = 60.0, limit: int = 50
    ) -> list[QueryRecord]:
        return self._rw.get_slow_queries(
            hours=hours, threshold_seconds=threshold_seconds, limit=limit
        )

    def failed(self, *, hours: int = 24, limit: int = 50) -> list[QueryRecord]:
        return self._rw.get_failed_queries(hours=hours, limit=limit)

    def running(self, *, limit: int = 100) -> list[QueryRecord]:
        return self._rw.get_running_queries(limit=limit)

    def expensive(self, *, hours: int = 24, limit: int = 20) -> list[QueryRecord]:
        return self._rw.get_expensive_queries(hours=hours, limit=limit)

    def details(self, query_id: int) -> list[QueryDetailStep]:
        return self._rw.get_query_details(query_id)

    def stats(self, query_id: int, *, include_explain: bool = False) -> QueryExecutionStats:
        return self._rw.get_query_execution_stats(query_id, include_explain=include_explain)

    def analyze(self, query_id: int, *, include_explain: bool = False) -> QueryAnalysisResult:
        return self._rw.analyze_query(query_id, include_explain=include_explain)

    def compare(
        self,
        query_id: int,
        *,
        current_window: str = "24h",
        baseline_window: str = "7d",
    ) -> QueryComparisonResult:
        return self._rw.compare_query_performance(
            query_id, current_window=current_window, baseline_window=baseline_window
        )

    def compare_template(
        self,
        sql_or_fingerprint: str,
        *,
        current_window: str = "24h",
        baseline_window: str = "7d",
    ) -> QueryComparisonResult:
        return self._rw.compare_query_template(
            sql_or_fingerprint, current_window=current_window, baseline_window=baseline_window
        )


class TablesNamespace(_BaseNamespace):
    """Table statistics, skew, sort state, columns, Spectrum, and health inspection."""

    def list(self, *, schema: str | None = None, limit: int = 500) -> builtins.list[dict[str, Any]]:
        return self._rw.list_tables(schema=schema, limit=limit)

    def stats(self, *, schema: str | None = None, limit: int = 500) -> builtins.list[TableInfo]:
        return self._rw.get_table_stats(schema=schema, limit=limit)

    def size(self, schema: str, table: str) -> TableInfo | None:
        return self._rw.get_table_size(schema, table)

    def distribution(self, schema: str, table: str) -> dict[str, Any]:
        return self._rw.get_table_distribution(schema, table)

    def sort_info(self, schema: str, table: str) -> TableSortInfo | None:
        return self._rw.get_table_sort_info(schema, table)

    def skew(self, schema: str, table: str) -> TableSkewInfo | None:
        return self._rw.get_table_skew(schema, table)

    def columns(self, schema: str, table: str) -> builtins.list[TableColumnInfo]:
        return self._rw.get_table_columns(schema, table)

    def inspect(self, schema: str, table: str, *, depth: str = "deep") -> TableInspectionResult:
        return self._rw.inspect_table(schema, table, depth=depth)

    def maintenance_plan(
        self, *, schema: str | None = None, limit: int = 500
    ) -> MaintenancePlanResult:
        return self._rw.get_maintenance_plan(schema=schema, limit=limit)


class StorageNamespace(_BaseNamespace):
    """Storage summary, largest tables, historical growth, and storage anomaly inspection."""

    def summary(self, *, top_n_largest: int = 20, limit: int = 500) -> StorageSummary:
        return self._rw.get_storage_summary(top_n_largest=top_n_largest, limit=limit)

    def largest(self, *, limit: int = 20) -> list[TableInfo]:
        return self._rw.get_largest_tables(limit=limit)

    def growth(self, schema: str, table: str, *, hours: int = 168) -> list[dict[str, Any]]:
        return self._rw.get_table_growth(schema, table, hours=hours)

    def trends(self, *, hours: int = 168) -> list[dict[str, Any]]:
        return self._rw.get_storage_trends(hours=hours)

    def inspect(self, *, top_n_largest: int = 20) -> StorageInspectionResult:
        return self._rw.inspect_storage(top_n_largest=top_n_largest)


class WorkloadNamespace(_BaseNamespace):
    """WLM queues, concurrency summary, per-user consumption, and contention analysis."""

    def wlm_metrics(self, *, hours: int = 24) -> list[WlmQueueStat]:
        return self._rw.get_wlm_metrics(hours=hours)

    def queue_stats(self, *, hours: int = 24) -> list[WlmQueueStat]:
        return self._rw.get_queue_statistics(hours=hours)

    def summary(self, *, hours: int = 24) -> WorkloadSummary:
        return self._rw.get_workload_summary(hours=hours)

    def analyze(self, *, hours: int = 24) -> WorkloadAnalysisResult:
        return self._rw.analyze_workload(hours=hours)

    def by_user(self, *, hours: int = 24, limit: int = 50) -> list[UserWorkloadStat]:
        return self._rw.get_user_workload_breakdown(hours=hours, limit=limit)


class SessionsNamespace(_BaseNamespace):
    """Active Redshift sessions, relation locks, and blocking-chain diagnostics."""

    def active(self, *, limit: int = 100) -> list[SessionRecord]:
        return self._rw.get_active_sessions(limit=limit)

    def locks(self, *, blocking_only: bool = False, limit: int = 100) -> list[LockRecord]:
        return self._rw.get_locks(blocking_only=blocking_only, limit=limit)

    def blocking_chains(self, *, limit: int = 200) -> BlockingAnalysisResult:
        return self._rw.detect_blocking_chains(limit=limit)


class CatalogNamespace(_BaseNamespace):
    """Redshift databases, schemas, and Spectrum external table inventory."""

    def databases(self, *, limit: int = 100) -> list[DatabaseSummary]:
        return self._rw.list_databases(limit=limit)

    def schemas(self, *, database: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        return self._rw.list_schemas(database=database, limit=limit)

    def external_tables(
        self, *, schema: str | None = None, limit: int = 200
    ) -> list[ExternalTableInfo]:
        return self._rw.get_external_tables(schema=schema, limit=limit)


class DiagnosticsNamespace(_BaseNamespace):
    """Alert logs, COPY load errors, maintenance plans, rules, and anomaly detection."""

    def alerts(self, *, hours: int = 24, limit: int = 100) -> list[AlertEventRecord]:
        return self._rw.get_alert_events(hours=hours, limit=limit)

    def load_errors(self, *, hours: int = 24, limit: int = 50) -> list[LoadErrorRecord]:
        return self._rw.get_load_errors(hours=hours, limit=limit)

    def maintenance_plan(
        self, *, schema: str | None = None, limit: int = 500
    ) -> MaintenancePlanResult:
        return self._rw.get_maintenance_plan(schema=schema, limit=limit)

    def anomalies(self, *, hours: int = 24) -> BaseReport:
        return self._rw.detect_anomalies(hours=hours)

    def configure_rules(self, overrides: dict[str, dict[str, Any]]) -> None:
        self._rw.configure_rules(overrides)

    def register_rule(self, rule: Rule, *, overwrite: bool = True) -> None:
        self._rw.register_rule(rule, overwrite=overwrite)

    def record_snapshot(self, *, hours: int = 24) -> int:
        return self._rw.record_snapshot(hours=hours)
