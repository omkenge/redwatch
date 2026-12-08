"""Unit tests for all 6 RedWatch collector plugins."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from redwatch.collectors import (
    ClusterHealthCollector,
    QueryPerformanceCollector,
    QueryResourceCollector,
    StorageCollector,
    TableHealthCollector,
    WorkloadCollector,
    create_default_collector_registry,
)
from redwatch.core.interfaces import (
    CloudWatchMetricsReader,
    CollectorContext,
    QueryExecutionResult,
    RedshiftConnector,
)
from redwatch.core.models import RecordType
from redwatch.types import RedshiftDeploymentType

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


class _FakeRedshiftConnector(RedshiftConnector):
    def __init__(self, rows_by_hint: dict[str, list[dict[str, Any]]]) -> None:
        self._rows_by_hint = rows_by_hint
        self.queries_run: list[str] = []

    @property
    def deployment_type(self) -> RedshiftDeploymentType:
        return RedshiftDeploymentType.PROVISIONED

    def connect(self) -> None:
        return None

    def execute_query(
        self,
        sql: str,
        *,
        statement_name: str | None = None,
        timeout_seconds: float | None = None,
    ) -> str:
        self.queries_run.append(sql)
        return statement_name or "stmt-fake"

    def get_query_status(self, statement_id: str) -> dict[str, Any]:
        return {"Status": "FINISHED"}

    def fetch_results(self, statement_id: str) -> QueryExecutionResult:
        rows = self._rows_by_hint.get(statement_id, [])
        return QueryExecutionResult(
            statement_id=statement_id, columns=[], rows=rows, total_rows=len(rows)
        )

    def close(self) -> None:
        return None


class _FakeCWReader(CloudWatchMetricsReader):
    def __init__(self, metrics: dict[str, float]) -> None:
        self._metrics = metrics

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
        if metric_name not in self._metrics:
            return []
        return [{"Timestamp": datetime.now(UTC), statistic: self._metrics[metric_name]}]


def _ctx(
    deployment_type: RedshiftDeploymentType = RedshiftDeploymentType.PROVISIONED,
    settings: dict[str, Any] | None = None,
) -> CollectorContext:
    return CollectorContext(
        cluster_id="analytics-prod",
        database="dev",
        region="us-east-1",
        deployment_type=deployment_type,
        environment="production",
        account_id="123456789012",
        settings=settings or {},
    )


def test_default_collector_registry_discovers_all_seven() -> None:
    reg = create_default_collector_registry()
    assert reg.list_names() == [
        "cluster_health",
        "kpi",
        "query_performance",
        "query_resource",
        "storage",
        "table_health",
        "workload",
    ]


def test_storage_collector_transforms_totals_schemas_and_tables() -> None:
    conn = _FakeRedshiftConnector(
        {
            "redwatch-storage": [
                {
                    "database_name": "dev",
                    "schema_name": "sales",
                    "table_id": 101,
                    "table_name": "orders",
                    "size_mb": 2048,
                    "row_count": 500000,
                    "pct_used": 12.5,
                },
                {
                    "database_name": "dev",
                    "schema_name": "marketing",
                    "table_id": 102,
                    "table_name": "clicks",
                    "size_mb": 1024,
                    "row_count": 1000000,
                    "pct_used": 6.25,
                },
            ]
        }
    )
    collector = StorageCollector(conn, sql_dir=SQL_DIR)
    ctx = _ctx(settings={"top_n_tables": 1, "max_schema_dimensions": 10})
    raw = collector.collect(ctx)
    records = collector.transform(raw, ctx)

    by_name = {r.metric_name: r for r in records if r.record_type == RecordType.METRIC}
    assert by_name["total_storage_gb"].metric_value == 3.0
    assert by_name["total_row_count"].metric_value == 1500000.0
    assert by_name["table_count"].metric_value == 2.0
    detail_tables = [r for r in records if r.metric_name == "table_storage_gb"]
    assert len(detail_tables) == 1
    assert detail_tables[0].metadata["table"] == "orders"


def test_query_performance_collector_redacts_query_text() -> None:
    conn = _FakeRedshiftConnector(
        {
            "redwatch-query_performance": [
                {
                    "query_id": 9901,
                    "database_name": "dev",
                    "user_id": 100,
                    "query_type": "Select",
                    "status": "completed",
                    "start_time": "2026-12-08T10:00:00Z",
                    "end_time": "2026-12-08T10:02:00Z",
                    "execution_seconds": 120.5,
                    "queue_seconds": 1.5,
                    "elapsed_seconds": 122.0,
                    "returned_rows": 42,
                    "returned_bytes": 4096,
                    "query_text": "SELECT * FROM users WHERE secret_key = 'super-secret-value'",
                }
            ]
        }
    )
    collector = QueryPerformanceCollector(conn, sql_dir=SQL_DIR)
    ctx = _ctx(settings={"top_n": 30, "lookback_minutes": 60, "redact_literals": True})
    records = collector.transform(collector.collect(ctx), ctx)

    dur = next(r for r in records if r.metric_name == "query_duration_seconds")
    assert dur.record_type == RecordType.DETAIL
    assert dur.metric_value == 120.5
    assert "super-secret-value" not in dur.metadata["query_text"]


def test_query_resource_collector_calculates_scan_and_spill() -> None:
    conn = _FakeRedshiftConnector(
        {
            "redwatch-query_resource": [
                {
                    "query_id": 55,
                    "database_name": "dev",
                    "user_id": 10,
                    "query_type": "Select",
                    "status": "completed",
                    "scan_bytes": 10 * 1024 * 1024,
                    "output_bytes": 1024,
                    "blocks_read": 100,
                    "blocks_write": 20,
                    "spilled_local_blocks": 64,
                    "spilled_remote_blocks": 36,
                    "step_duration_us": 500000,
                    "is_diskbased": 1,
                }
            ]
        }
    )
    collector = QueryResourceCollector(conn, sql_dir=SQL_DIR)
    ctx = _ctx()
    records = collector.transform(collector.collect(ctx), ctx)
    metrics = {r.metric_name: r.metric_value for r in records if r.record_type == RecordType.METRIC}
    assert metrics["total_scan_mb"] == 10.0
    assert metrics["total_disk_spill_mb"] == 100.0
    assert metrics["disk_spill_queries_count"] == 1.0


def test_cluster_health_collector_provisioned_and_serverless() -> None:
    cw_prov = _FakeCWReader(
        {
            "CPUUtilization": 62.5,
            "PercentageDiskSpaceUsed": 48.0,
            "DatabaseConnections": 14.0,
            "HealthStatus": 1.0,
        }
    )
    conn = _FakeRedshiftConnector({"redwatch-cluster-probe": [{"active_sessions": 7}]})
    collector = ClusterHealthCollector(cw_reader=cw_prov, connector=conn, sql_dir=SQL_DIR)
    prov_ctx = _ctx(RedshiftDeploymentType.PROVISIONED)
    records = collector.transform(collector.collect(prov_ctx), prov_ctx)
    metrics = {r.metric_name: r.metric_value for r in records}
    assert metrics["cpu_utilization_pct"] == 62.5
    assert metrics["active_sessions"] == 7.0

    cw_serv = _FakeCWReader({"ComputeCapacity": 32.0, "DatabaseConnections": 9.0})
    collector_serv = ClusterHealthCollector(cw_reader=cw_serv, connector=None)
    ctx_serv = _ctx(RedshiftDeploymentType.SERVERLESS)
    serv_records = collector_serv.transform(collector_serv.collect(ctx_serv), ctx_serv)
    serv_metrics = {r.metric_name: r.metric_value for r in serv_records}
    assert serv_metrics["compute_capacity_rpus"] == 32.0


def test_workload_and_table_health_collectors() -> None:
    conn = _FakeRedshiftConnector(
        {
            "redwatch-workload": [
                {
                    "active_queries": 4,
                    "queued_queries": 1,
                    "completed_queries": 18,
                    "failed_queries": 2,
                    "cancelled_queries": 0,
                    "total_queries": 20,
                    "avg_queue_seconds": 1.25,
                }
            ],
            "redwatch-table_health": [
                {
                    "database_name": "dev",
                    "schema_name": "public",
                    "table_id": 1,
                    "table_name": "events",
                    "size_mb": 4096,
                    "unsorted_pct": 35.0,
                    "stats_off_pct": 15.0,
                    "skew_rows": 4.2,
                    "skew_sortkey1": 1.1,
                    "vacuum_sort_benefit_pct": 12.0,
                    "diststyle": "KEY(user_id)",
                    "sortkey1": "event_ts",
                }
            ],
        }
    )
    ctx = _ctx(settings={"lookback_minutes": 10, "top_n_tables": 25})
    wl = WorkloadCollector(conn, sql_dir=SQL_DIR)
    wl_metrics = {r.metric_name: r.metric_value for r in wl.transform(wl.collect(ctx), ctx)}
    assert wl_metrics["query_throughput_per_min"] == 2.0
    assert wl_metrics["query_failure_rate_pct"] == 10.0

    th = TableHealthCollector(conn, sql_dir=SQL_DIR)
    th_metrics = {
        r.metric_name: r.metric_value
        for r in th.transform(th.collect(ctx), ctx)
        if r.record_type == RecordType.METRIC
    }
    assert th_metrics["tables_needing_vacuum_count"] == 1.0
    assert th_metrics["tables_needing_analyze_count"] == 1.0
    assert th_metrics["max_table_unsorted_pct"] == 35.0
