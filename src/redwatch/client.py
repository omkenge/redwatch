"""RedshiftWatch — Primary Python SDK entrypoint for Amazon Redshift observability."""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from pydantic import SecretStr

from redwatch.analysis import QueryAnalyzer, TableAnalyzer, WorkloadAnalyzer, correlate_root_causes
from redwatch.collectors import (
    ClusterCollector,
    DiagnosticsCollector,
    QueryCollector,
    SessionCollector,
    StorageCollector,
    TableCollector,
    WorkloadCollector,
)
from redwatch.config import AuthMethod, DeploymentType, RedwatchConfig, TransportMode
from redwatch.core import (
    AlertEventRecord,
    BaseReport,
    BlockingAnalysisResult,
    ClusterInfo,
    ClusterInspectionResult,
    ClusterMetrics,
    DatabaseSummary,
    ExternalTableInfo,
    Finding,
    LoadErrorRecord,
    LockRecord,
    MaintenancePlanResult,
    QueryAnalysisResult,
    QueryComparisonResult,
    QueryDetailStep,
    QueryExecutionStats,
    QueryRecord,
    RedshiftCapabilities,
    SessionRecord,
    StorageInspectionResult,
    StorageSummary,
    TableColumnInfo,
    TableInfo,
    TableInspectionResult,
    TableSkewInfo,
    TableSortInfo,
    UserWorkloadStat,
    WlmQueueStat,
    WorkloadAnalysisResult,
    WorkloadSummary,
    probe_capabilities,
)
from redwatch.core.connection import RedshiftConnection
from redwatch.exceptions import ConfigurationError, HistoryStoreError
from redwatch.history import HistoryStore, create_history_store, parse_window_hours
from redwatch.intelligence import (
    Rule,
    RuleContext,
    RuleRegistry,
    compute_health_score,
    detect_anomalies,
    extract_recommendations,
)
from redwatch.namespaces import (
    CatalogNamespace,
    ClusterNamespace,
    DiagnosticsNamespace,
    QueriesNamespace,
    SessionsNamespace,
    StorageNamespace,
    TablesNamespace,
    WorkloadNamespace,
)
from redwatch.sql import fingerprint_sql


class RedshiftWatch:
    """Production Python SDK for deep Amazon Redshift observability."""

    def __init__(
        self,
        *,
        host: str | None = None,
        port: int = 5439,
        database: str = "dev",
        user: str | None = None,
        password: str | None = None,
        cluster_identifier: str | None = None,
        workgroup_name: str | None = None,
        deployment_type: DeploymentType | str | None = None,
        auth: AuthMethod | str | None = None,
        db_user: str | None = None,
        region: str = "us-east-1",
        profile: str | None = None,
        assume_role_arn: str | None = None,
        assume_role_external_id: str | None = None,
        secret_arn: str | None = None,
        read_only: bool = True,
        query_timeout_seconds: float = 60.0,
        cache_ttl_seconds: float = 30.0,
        history_store: str | HistoryStore | None = None,
        config: RedwatchConfig | None = None,
        connection: RedshiftConnection | None = None,
    ) -> None:
        if config is not None:
            self._config = config
        else:
            resolved_type = (
                DeploymentType(deployment_type)
                if deployment_type is not None
                else (
                    DeploymentType.SERVERLESS
                    if workgroup_name and not cluster_identifier
                    else DeploymentType.PROVISIONED
                )
            )
            if auth is not None:
                resolved_auth = AuthMethod(auth)
            elif secret_arn:
                resolved_auth = AuthMethod.SECRETS_MANAGER
            elif password is not None:
                resolved_auth = AuthMethod.PASSWORD
            else:
                resolved_auth = AuthMethod.IAM

            transport = (
                TransportMode.DIRECT
                if resolved_auth == AuthMethod.PASSWORD
                else TransportMode.DATA_API
            )
            try:
                self._config = RedwatchConfig(
                    deployment_type=resolved_type,
                    auth=resolved_auth,
                    transport=transport,
                    host=host,
                    port=port,
                    database=database,
                    user=user,
                    password=SecretStr(password) if password is not None else None,
                    cluster_identifier=cluster_identifier,
                    workgroup_name=workgroup_name,
                    db_user=db_user or user,
                    region=region,
                    profile=profile,
                    assume_role_arn=assume_role_arn,
                    assume_role_external_id=assume_role_external_id,
                    secret_arn=secret_arn,
                    read_only=read_only,
                    query_timeout_seconds=query_timeout_seconds,
                    cache_ttl_seconds=cache_ttl_seconds,
                    history_store=history_store if isinstance(history_store, str) else None,
                )
            except Exception as exc:
                raise ConfigurationError(f"Invalid Redwatch configuration: {exc}") from exc

        self._conn = connection or RedshiftConnection(self._config)
        self._history: HistoryStore | None = (
            history_store
            if isinstance(history_store, HistoryStore)
            else create_history_store(self._config.history_store)
        )
        self._rules = RuleRegistry()

        self._cluster = ClusterCollector(self._conn, self._config)
        self._queries = QueryCollector(self._conn, self._config)
        self._tables = TableCollector(self._conn, self._config)
        self._storage = StorageCollector(self._conn, self._config)
        self._workload = WorkloadCollector(self._conn, self._config)
        self._sessions = SessionCollector(self._conn, self._config)
        self._diagnostics = DiagnosticsCollector(self._conn, self._config)

        self._query_analyzer = QueryAnalyzer(
            self._queries, self._config, self._rules, self._history
        )
        self._table_analyzer = TableAnalyzer(
            self._tables, self._config, self._rules, self._history
        )
        self._workload_analyzer = WorkloadAnalyzer(
            self._workload, self._queries, self._cluster, self._config, self._rules
        )

        # Quick-discovery domain namespaces (rw.<domain>.<action>)
        self.cluster = ClusterNamespace(self)
        self.queries = QueriesNamespace(self)
        self.tables = TablesNamespace(self)
        self.storage = StorageNamespace(self)
        self.workload = WorkloadNamespace(self)
        self.sessions = SessionsNamespace(self)
        self.catalog = CatalogNamespace(self)
        self.diagnostics = DiagnosticsNamespace(self)

    def __enter__(self) -> RedshiftWatch:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    @property
    def config(self) -> RedwatchConfig:
        """Return active SDK configuration."""
        return self._config

    @property
    def history(self) -> HistoryStore | None:
        """Return optional configured HistoryStore."""
        return self._history

    def close(self) -> None:
        """Close connection pools, caches, and optional history store handles."""
        self._conn.close()
        if self._history is not None:
            self._history.close()

    # ------------------------------------------------------------------
    # Connectivity & Capabilities
    # ------------------------------------------------------------------
    def test_connection(self) -> bool:
        """Verify live connectivity to Redshift using a read-only SELECT 1 probe."""
        return self._conn.test_connection()

    def get_capabilities(self, *, probe_permissions: bool = False) -> RedshiftCapabilities:
        """Inspect deployment-aware and permission-aware system-view capabilities."""
        cw_ok = False
        if probe_permissions:
            try:
                self._cluster.get_connection_metrics(hours=1)
                cw_ok = True
            except Exception:  # noqa: BLE001
                cw_ok = False
        return probe_capabilities(
            self._conn,
            self._config.deployment_type,
            self._config.transport,
            probe_permissions=probe_permissions,
            cloudwatch_available=cw_ok,
        )

    # ------------------------------------------------------------------
    # Module 1: Cluster Observability
    # ------------------------------------------------------------------
    def get_cluster_info(self) -> ClusterInfo:
        return self._cluster.get_cluster_info()

    def get_cluster_metrics(self, *, hours: int = 24, period: int = 300) -> ClusterMetrics:
        return self._cluster.get_cluster_metrics(hours=hours, period=period)

    def get_cpu_utilization(self, *, hours: int = 24, period: int = 300) -> Any:
        return self._cluster.get_cpu_utilization(hours=hours, period=period)

    def get_storage_utilization(self, *, hours: int = 24, period: int = 300) -> Any:
        return self._cluster.get_storage_utilization(hours=hours, period=period)

    def get_connection_metrics(self, *, hours: int = 24, period: int = 300) -> Any:
        return self._cluster.get_connection_metrics(hours=hours, period=period)

    def get_serverless_metrics(self, *, hours: int = 24, period: int = 300) -> ClusterMetrics:
        return self._cluster.get_serverless_metrics(hours=hours, period=period)

    def inspect_cluster(self, *, hours: int = 24, period: int = 300) -> ClusterInspectionResult:
        """Inspect cluster infrastructure metrics and evaluate cluster-level rules."""
        info = self.get_cluster_info()
        metrics = self.get_cluster_metrics(hours=hours, period=period)
        ctx = RuleContext(cluster_metrics=metrics)
        findings = detect_anomalies(ctx, registry=self._rules, rule_configs=self._config.rules)
        metric_map = {
            "status": info.status,
            "cpu_utilization_pct": metrics.cpu_utilization_pct,
            "percentage_disk_space_used": metrics.percentage_disk_space_used,
            "database_connections": metrics.database_connections,
            "compute_capacity_rpus": metrics.compute_capacity_rpus,
        }
        return ClusterInspectionResult(
            summary=(
                f"Cluster {info.target_id} ({info.deployment_type.value}, status={info.status})"
            ),
            metrics=metric_map,
            findings=findings,
            recommendations=extract_recommendations(findings),
            evidence={"unsupported_metrics": metrics.unsupported_metrics},
            health_score=compute_health_score(findings),
            root_causes=correlate_root_causes(findings, metrics=metric_map),
            target_id=info.target_id,
        )

    # ------------------------------------------------------------------
    # Module 2 & 3: Query Observability & Deep Diagnostics
    # ------------------------------------------------------------------
    def get_query_history(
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
        return self._queries.get_query_history(
            hours=hours,
            limit=limit,
            user_id=user_id,
            database=database,
            query_type=query_type,
            status=status,
            min_duration_seconds=min_duration_seconds,
        )

    def get_slow_queries(
        self, *, hours: int = 24, threshold_seconds: float = 60.0, limit: int = 50
    ) -> list[QueryRecord]:
        return self._queries.get_slow_queries(
            hours=hours, threshold_seconds=threshold_seconds, limit=limit
        )

    def get_failed_queries(self, *, hours: int = 24, limit: int = 50) -> list[QueryRecord]:
        return self._queries.get_failed_queries(hours=hours, limit=limit)

    def get_running_queries(self, *, limit: int = 100) -> list[QueryRecord]:
        return self._queries.get_running_queries(limit=limit)

    def get_query_details(self, query_id: int) -> list[QueryDetailStep]:
        return self._queries.get_query_details(query_id=query_id)

    def get_expensive_queries(self, *, hours: int = 24, limit: int = 20) -> list[QueryRecord]:
        return self._queries.get_expensive_queries(hours=hours, limit=limit)

    def get_query_execution_stats(
        self, query_id: int, *, include_explain: bool = False
    ) -> QueryExecutionStats:
        return self._queries.get_query_execution_stats(
            query_id=query_id, include_explain=include_explain
        )

    def analyze_query(self, query_id: int, *, include_explain: bool = False) -> QueryAnalysisResult:
        return self._query_analyzer.analyze_query(query_id, include_explain=include_explain)

    # ------------------------------------------------------------------
    # Module 4 & 7: Table Observability & Deep Inspection
    # ------------------------------------------------------------------
    def list_tables(self, *, schema: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        return self._tables.list_tables(schema=schema, limit=limit)

    def get_table_stats(self, *, schema: str | None = None, limit: int = 500) -> list[TableInfo]:
        return self._tables.get_table_stats(schema=schema, limit=limit)

    def get_table_size(self, schema: str, table: str) -> TableInfo | None:
        return self._tables.get_table_size(schema, table)

    def get_table_distribution(self, schema: str, table: str) -> dict[str, Any]:
        return self._tables.get_table_distribution(schema, table)

    def get_table_sort_info(self, schema: str, table: str) -> TableSortInfo | None:
        return self._tables.get_table_sort_info(schema, table)

    def get_table_skew(self, schema: str, table: str) -> TableSkewInfo | None:
        return self._tables.get_table_skew(schema, table)

    def get_table_columns(self, schema: str, table: str) -> list[TableColumnInfo]:
        return self._tables.get_table_columns(schema, table)

    def inspect_table(
        self, schema: str, table: str, *, depth: str = "deep"
    ) -> TableInspectionResult:
        return self._table_analyzer.inspect_table(schema, table, depth=depth)

    # ------------------------------------------------------------------
    # Module 5: Storage Observability
    # ------------------------------------------------------------------
    def get_storage_summary(self, *, top_n_largest: int = 20, limit: int = 500) -> StorageSummary:
        return self._storage.get_storage_summary(top_n_largest=top_n_largest, limit=limit)

    def get_largest_tables(self, *, limit: int = 20) -> list[TableInfo]:
        return self._storage.get_largest_tables(limit=limit)

    def get_table_growth(
        self, schema: str, table: str, *, hours: int = 168
    ) -> list[dict[str, Any]]:
        """Return historical table size snapshots (requires configured history_store)."""
        if self._history is None:
            raise HistoryStoreError(
                "get_table_growth() requires a configured history_store "
                "(e.g. history_store='sqlite:///redshift_history.db')."
            )
        return self._history.get_table_size_history(f"{schema}.{table}", hours=hours)

    def get_storage_trends(self, *, hours: int = 168) -> list[dict[str, Any]]:
        """Return historical cluster storage totals (requires configured history_store)."""
        if self._history is None:
            raise HistoryStoreError(
                "get_storage_trends() requires a configured history_store "
                "(e.g. history_store='sqlite:///redshift_history.db')."
            )
        return self._history.get_storage_trends(hours=hours)

    def inspect_storage(self, *, top_n_largest: int = 20) -> StorageInspectionResult:
        """Inspect storage distribution and evaluate table storage growth anomalies."""
        summary = self.get_storage_summary(top_n_largest=top_n_largest)
        prev_sizes: dict[str, float] = {}
        if self._history is not None:
            for tbl in summary.largest_tables:
                fq = f"{tbl.schema_name}.{tbl.table_name}"
                prev = self._history.get_previous_table_size(fq, current_size_mb=tbl.size_mb)
                if prev is not None:
                    prev_sizes[fq] = prev
        ctx = RuleContext(tables=summary.largest_tables, table_previous_sizes_mb=prev_sizes)
        findings = detect_anomalies(ctx, registry=self._rules, rule_configs=self._config.rules)
        metrics = {
            "total_size_gb": summary.total_size_gb,
            "total_rows": summary.total_rows,
            "table_count": summary.table_count,
            "schema_count": summary.schema_count,
        }
        return StorageInspectionResult(
            summary=f"Storage: {summary.total_size_gb:.2f} GB across {summary.table_count} tables",
            metrics=metrics,
            findings=findings,
            recommendations=extract_recommendations(findings),
            evidence={"by_schema_mb": summary.by_schema_mb},
            health_score=compute_health_score(findings),
            root_causes=correlate_root_causes(findings, metrics=metrics),
            storage=summary,
        )

    # ------------------------------------------------------------------
    # Module 6: Workload Management Observability
    # ------------------------------------------------------------------
    def get_wlm_metrics(self, *, hours: int = 24) -> list[WlmQueueStat]:
        return self._workload.get_wlm_metrics(hours=hours)

    def get_queue_statistics(self, *, hours: int = 24) -> list[WlmQueueStat]:
        return self._workload.get_queue_statistics(hours=hours)

    def get_workload_summary(self, *, hours: int = 24) -> WorkloadSummary:
        return self._workload.get_workload_summary(hours=hours)

    def analyze_workload(self, *, hours: int = 24) -> WorkloadAnalysisResult:
        return self._workload_analyzer.analyze_workload(hours=hours)

    def get_user_workload_breakdown(
        self, *, hours: int = 24, limit: int = 50
    ) -> list[UserWorkloadStat]:
        return self._sessions.get_user_workload_breakdown(hours=hours, limit=limit)

    # ------------------------------------------------------------------
    # Sessions, Locks, Alerts, Load Errors & Redshift Catalog Inventory
    # ------------------------------------------------------------------
    def get_active_sessions(self, *, limit: int = 100) -> list[SessionRecord]:
        return self._sessions.get_active_sessions(limit=limit)

    def get_locks(self, *, blocking_only: bool = False, limit: int = 100) -> list[LockRecord]:
        return self._sessions.get_locks(blocking_only=blocking_only, limit=limit)

    def detect_blocking_chains(self, *, limit: int = 200) -> BlockingAnalysisResult:
        return self._sessions.detect_blocking_chains(limit=limit)

    def get_alert_events(self, *, hours: int = 24, limit: int = 100) -> list[AlertEventRecord]:
        return self._diagnostics.get_alert_events(hours=hours, limit=limit)

    def get_load_errors(self, *, hours: int = 24, limit: int = 50) -> list[LoadErrorRecord]:
        return self._diagnostics.get_load_errors(hours=hours, limit=limit)

    def get_maintenance_plan(
        self, *, schema: str | None = None, limit: int = 500
    ) -> MaintenancePlanResult:
        tables = self._tables.get_table_stats(schema=schema, limit=limit)
        return self._diagnostics.build_maintenance_plan(tables)

    def list_databases(self, *, limit: int = 100) -> list[DatabaseSummary]:
        return self._diagnostics.list_databases(limit=limit)

    def list_schemas(
        self, *, database: str | None = None, limit: int = 200
    ) -> list[dict[str, Any]]:
        return self._diagnostics.list_schemas(database=database, limit=limit)

    def get_external_tables(
        self, *, schema: str | None = None, limit: int = 200
    ) -> list[ExternalTableInfo]:
        return self._diagnostics.get_external_tables(schema=schema, limit=limit)

    # ------------------------------------------------------------------
    # Module 8, 9, 10: Rules, Anomaly Detection, Historical Comparison
    # ------------------------------------------------------------------
    def configure_rules(self, overrides: dict[str, dict[str, Any]]) -> None:
        """Update thresholds or enable/disable built-in intelligence rules."""
        self._config.apply_rule_overrides(overrides)

    def register_rule(self, rule: Rule, *, overwrite: bool = True) -> None:
        """Register a custom developer-defined intelligence rule."""
        self._rules.register(rule, overwrite=overwrite)

    def detect_anomalies(self, *, hours: int = 24) -> BaseReport:
        """Run bounded concurrent telemetry collection + full rule & root-cause analysis."""
        with ThreadPoolExecutor(max_workers=min(4, self._config.max_concurrency)) as pool:
            f_queries = pool.submit(self.get_query_history, hours=hours, limit=100)
            f_tables = pool.submit(self.get_table_stats, limit=200)
            f_workload = pool.submit(self.get_workload_summary, hours=hours)

            queries = f_queries.result()
            tables = f_tables.result()
            workload = f_workload.result()

        cluster_metrics: ClusterMetrics | None = None
        try:
            cluster_metrics = self.get_cluster_metrics(hours=hours)
        except Exception:  # noqa: BLE001
            cluster_metrics = None

        baselines: dict[int, float] = {}
        prev_sizes: dict[str, float] = {}
        if self._history is not None:
            for q in queries:
                b = self._history.get_query_baseline(q.query_id)
                if b is None and q.query_fingerprint:
                    b = self._history.get_fingerprint_baseline(q.query_fingerprint)
                if b is not None:
                    baselines[q.query_id] = b
            for t in tables:
                fq = f"{t.schema_name}.{t.table_name}"
                p = self._history.get_previous_table_size(fq, current_size_mb=t.size_mb)
                if p is not None:
                    prev_sizes[fq] = p

        ctx = RuleContext(
            cluster_metrics=cluster_metrics,
            queries=queries,
            tables=tables,
            workload=workload,
            query_baselines=baselines,
            table_previous_sizes_mb=prev_sizes,
        )
        findings: list[Finding] = detect_anomalies(
            ctx, registry=self._rules, rule_configs=self._config.rules
        )
        metrics: dict[str, Any] = {
            "queries_analyzed": len(queries),
            "tables_analyzed": len(tables),
            "failure_rate_pct": workload.failure_rate_pct,
            "avg_queue_seconds": workload.avg_queue_seconds,
            "cpu_utilization_pct": cluster_metrics.cpu_utilization_pct if cluster_metrics else None,
        }
        return BaseReport(
            summary=f"Evaluated {len(self._rules.list_rules())} rules: {len(findings)} finding(s).",
            metrics=metrics,
            findings=findings,
            recommendations=extract_recommendations(findings),
            health_score=compute_health_score(findings),
            root_causes=correlate_root_causes(findings, metrics=metrics),
        )

    def record_snapshot(self, *, hours: int = 24) -> int:
        """Persist current query runs, table sizes, storage total, and findings to history_store."""
        if self._history is None:
            raise HistoryStoreError(
                "record_snapshot() requires a configured history_store "
                "(e.g. history_store='sqlite:///redshift_history.db')."
            )
        queries = self.get_query_history(hours=hours, limit=200)
        storage = self.get_storage_summary(top_n_largest=200)
        workload = self.get_workload_summary(hours=hours)

        for q in queries:
            self._history.record_query_run(
                query_id=q.query_id,
                execution_seconds=q.execution_seconds,
                queue_seconds=q.queue_seconds,
                recorded_at=q.start_time,
                query_fingerprint=q.query_fingerprint,
            )
        for tbl in storage.largest_tables:
            self._history.record_table_size(
                table_fqn=f"{tbl.schema_name}.{tbl.table_name}",
                size_mb=tbl.size_mb,
                row_count=tbl.row_count,
            )
        self._history.record_storage_total(
            total_size_gb=storage.total_size_gb, table_count=storage.table_count
        )
        self._history.record_workload(workload)
        report = self.detect_anomalies(hours=hours)
        self._history.record_findings(report.findings)
        return len(queries) + len(storage.largest_tables)

    def _build_query_comparison(
        self,
        *,
        query_id: int,
        template_fingerprint: str,
        label: str,
        cur_obs: list[Any],
        base_obs: list[Any],
        current_window: str,
        baseline_window: str,
    ) -> QueryComparisonResult:
        cur_avg = (sum(v for _, v in cur_obs) / len(cur_obs)) if cur_obs else None
        base_avg = (sum(v for _, v in base_obs) / len(base_obs)) if base_obs else None
        ratio: float | None = None
        regressed = False
        multiplier = self._config.rules["query_regression"].multiplier or 1.5
        if cur_avg is not None and base_avg is not None and base_avg > 0:
            ratio = round(cur_avg / base_avg, 4)
            regressed = ratio >= multiplier

        if cur_avg is None or base_avg is None:
            summary = f"Insufficient historical observations for {label}."
        else:
            summary = (
                f"{label}: current={cur_avg:.2f}s ({current_window}), "
                f"baseline={base_avg:.2f}s ({baseline_window}), ratio={ratio:.2f}x"
            )
        return QueryComparisonResult(
            query_id=query_id,
            template_fingerprint=template_fingerprint,
            current_window=current_window,
            baseline_window=baseline_window,
            current_avg_seconds=round(cur_avg, 4) if cur_avg is not None else None,
            baseline_avg_seconds=round(base_avg, 4) if base_avg is not None else None,
            regression_ratio=ratio,
            regressed=regressed,
            sample_count_current=len(cur_obs),
            sample_count_baseline=len(base_obs),
            summary=summary,
        )

    def compare_query_performance(
        self,
        query_id: int,
        *,
        current_window: str = "24h",
        baseline_window: str = "7d",
    ) -> QueryComparisonResult:
        """Compare stored query performance across two time windows (requires history_store)."""
        if self._history is None:
            raise HistoryStoreError(
                "compare_query_performance() requires a configured history_store."
            )
        cur_hours = parse_window_hours(current_window)
        base_hours = parse_window_hours(baseline_window)
        return self._build_query_comparison(
            query_id=query_id,
            template_fingerprint="",
            label=f"Query {query_id}",
            cur_obs=self._history.get_query_observations(query_id, hours=cur_hours),
            base_obs=self._history.get_query_observations(query_id, hours=base_hours),
            current_window=current_window,
            baseline_window=baseline_window,
        )

    def compare_query_template(
        self,
        sql_or_fingerprint: str,
        *,
        current_window: str = "24h",
        baseline_window: str = "7d",
    ) -> QueryComparisonResult:
        """Compare recurring query runs sharing a normalized SQL fingerprint across windows."""
        if self._history is None:
            raise HistoryStoreError(
                "compare_query_template() requires a configured history_store."
            )
        clean = sql_or_fingerprint.strip()
        is_hex16 = len(clean) == 16 and all(c in "0123456789abcdef" for c in clean.lower())
        fp = clean.lower() if is_hex16 else fingerprint_sql(clean)
        cur_hours = parse_window_hours(current_window)
        base_hours = parse_window_hours(baseline_window)
        return self._build_query_comparison(
            query_id=0,
            template_fingerprint=fp,
            label=f"Template {fp}",
            cur_obs=self._history.get_fingerprint_observations(fp, hours=cur_hours),
            base_obs=self._history.get_fingerprint_observations(fp, hours=base_hours),
            current_window=current_window,
            baseline_window=baseline_window,
        )


def list_supported_modules() -> Sequence[str]:
    """Return built-in Redwatch observability modules."""
    return (
        "cluster",
        "queries",
        "tables",
        "storage",
        "workload",
        "sessions",
        "catalog",
        "diagnostics",
        "intelligence",
        "history",
    )
