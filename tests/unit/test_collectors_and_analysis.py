"""Unit tests for Cluster, Query, Table, Storage, and Workload collectors & analyzers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest

from redwatch import DeploymentType, RedshiftWatch, UnsupportedCapabilityError
from redwatch.config import RedwatchConfig
from redwatch.core.connection import RedshiftConnection


class _RoutingDataClient:
    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self._stmts: dict[str, str] = {}
        self._seq = 0

    def execute_statement(self, **kwargs: Any) -> dict[str, Any]:
        self._seq += 1
        sid = f"stmt-{self._seq}"
        self._stmts[sid] = str(kwargs.get("StatementName") or "adhoc")
        return {"Id": sid}

    def describe_statement(self, **kwargs: Any) -> dict[str, Any]:
        return {"Status": "FINISHED", "HasResultSet": True}

    def get_statement_result(self, **kwargs: Any) -> dict[str, Any]:
        name = self._stmts[kwargs["Id"]]
        rows: list[dict[str, Any]] = self._handler(name)
        if not rows:
            return {"ColumnMetadata": [], "Records": []}
        cols = list(rows[0].keys())
        records = []
        for row in rows:
            rec = []
            for c in cols:
                v = row[c]
                if v is None:
                    rec.append({"isNull": True})
                elif isinstance(v, bool):
                    rec.append({"booleanValue": v})
                elif isinstance(v, int):
                    rec.append({"longValue": v})
                elif isinstance(v, float):
                    rec.append({"doubleValue": v})
                else:
                    rec.append({"stringValue": str(v)})
            records.append(rec)
        return {"ColumnMetadata": [{"label": c} for c in cols], "Records": records}


class _FakeCloudWatch:
    def get_metric_statistics(self, **kwargs: Any) -> dict[str, Any]:
        metric = kwargs["MetricName"]
        stat = kwargs["Statistics"][0]
        val_map = {
            "CPUUtilization": 91.5,
            "DatabaseConnections": 22.0,
            "PercentageDiskSpaceUsed": 88.0,
            "ReadIOPS": 120.0,
            "WriteIOPS": 45.0,
            "HealthStatus": 1.0,
        }
        if metric not in val_map:
            return {"Datapoints": []}
        return {
            "Datapoints": [
                {"Timestamp": datetime.now(timezone.utc), stat: val_map[metric], "Unit": "Percent"}
            ]
        }


class _FakeRedshiftApi:
    def describe_clusters(self, **_kwargs: Any) -> dict[str, Any]:
        return {
            "Clusters": [
                {
                    "ClusterIdentifier": "prod-rs",
                    "ClusterStatus": "available",
                    "NodeType": "ra3.xlplus",
                    "NumberOfNodes": 2,
                    "Endpoint": {
                        "Address": "prod-rs.abc.ap-south-1.redshift.amazonaws.com",
                        "Port": 5439,
                    },
                    "Encrypted": True,
                }
            ]
        }


def _build_mock_watch() -> RedshiftWatch:
    def _route(stmt: str) -> list[dict[str, Any]]:
        if stmt in {"redwatch-query-history", "redwatch-query-lookup"}:
            return [
                {
                    "query_id": 12345,
                    "user_id": 100,
                    "database_name": "analytics",
                    "query_type": "SELECT",
                    "status": "completed",
                    "start_time": "2026-12-08T10:00:00Z",
                    "end_time": "2026-12-08T10:03:00Z",
                    "execution_seconds": 180.0,
                    "queue_seconds": 15.0,
                    "elapsed_seconds": 195.0,
                    "returned_rows": 500,
                    "returned_bytes": 4096,
                    "query_text": "SELECT * FROM public.orders WHERE secret = 'abc'",
                }
            ]
        if stmt == "redwatch-query-detail":
            return [
                {
                    "query_id": 12345,
                    "step_name": "scan",
                    "segment_id": 0,
                    "step_id": 0,
                    "duration_seconds": 90.0,
                    "input_bytes": 6 * 1024 * 1024 * 1024,
                    "output_bytes": 1024,
                    "output_rows": 500,
                    "blocks_read": 2000,
                    "blocks_write": 300,
                    "spilled_local_blocks": 250,
                    "spilled_remote_blocks": 50,
                    "is_disk_based": 1,
                }
            ]
        if stmt in {"redwatch-table-stats", "redwatch-storage-summary", "redwatch-largest-tables"}:
            return [
                {
                    "database_name": "analytics",
                    "schema_name": "public",
                    "table_name": "orders",
                    "table_id": 101,
                    "size_mb": 4096.0,
                    "row_count": 10_000_000,
                    "pct_used": 25.0,
                    "diststyle": "KEY(customer_id)",
                    "sortkey1": "order_date",
                    "sortkey_num": 1,
                    "unsorted_pct": 32.0,
                    "stats_off_pct": 18.0,
                    "skew_rows": 5.5,
                    "skew_sortkey1": 1.2,
                    "vacuum_sort_benefit_pct": 15.0,
                }
            ]
        if stmt == "redwatch-table-columns":
            return [
                {
                    "schema_name": "public",
                    "table_name": "orders",
                    "column_name": "order_id",
                    "ordinal_position": 1,
                    "data_type": "bigint",
                    "is_nullable": "NO",
                }
            ]
        if stmt == "redwatch-slice-skew":
            return [{"slice": 0, "used_mb": 100.0}, {"slice": 1, "used_mb": 500.0}]
        if stmt == "redwatch-workload-summary":
            return [
                {
                    "total_queries": 100,
                    "running_queries": 4,
                    "queued_queries": 3,
                    "completed_queries": 85,
                    "failed_queries": 12,
                    "cancelled_queries": 3,
                    "avg_execution_seconds": 12.0,
                    "p95_execution_seconds": 80.0,
                    "avg_queue_seconds": 14.0,
                    "max_queue_seconds": 45.0,
                }
            ]
        if stmt in {"redwatch-wlm-metrics", "redwatch-queue-stats"}:
            return [
                {
                    "service_class": 6,
                    "query_count": 100,
                    "completed_count": 85,
                    "failed_count": 15,
                    "avg_execution_seconds": 12.0,
                    "avg_queue_seconds": 14.0,
                    "max_queue_seconds": 45.0,
                }
            ]
        if stmt == "redwatch-list-tables":
            return [{"schema_name": "public", "table_name": "orders", "table_type": "BASE TABLE"}]
        return [{"ok": 1}]

    cfg = RedwatchConfig(
        deployment_type=DeploymentType.PROVISIONED,
        cluster_identifier="prod-rs",
        database="analytics",
        db_user="monitor",
        region="ap-south-1",
    )
    conn = RedshiftConnection(
        cfg,
        redshift_data_client=_RoutingDataClient(_route),
        cloudwatch_client=_FakeCloudWatch(),
        redshift_client=_FakeRedshiftApi(),
    )
    return RedshiftWatch(config=cfg, connection=conn)


def test_cluster_query_table_storage_and_workload_apis() -> None:
    rw = _build_mock_watch()
    info = rw.get_cluster_info()
    assert info.node_type == "ra3.xlplus"
    assert rw.get_cpu_utilization().latest_value == 91.5
    assert rw.get_storage_utilization().latest_value == 88.0
    assert rw.get_connection_metrics().latest_value == 22.0
    with pytest.raises(UnsupportedCapabilityError):
        rw.get_serverless_metrics()

    cluster_rep = rw.inspect_cluster()
    assert {f.rule_id for f in cluster_rep.findings} == {"HIGH_CPU", "STORAGE_PRESSURE"}

    q_rep = rw.analyze_query(12345)
    issue_ids = {f.rule_id for f in q_rep.performance_issues}
    assert {"SLOW_QUERY", "HIGH_SCAN_VOLUME", "DISK_SPILL"}.issubset(issue_ids)
    assert len(q_rep.root_causes) >= 1

    t_rep = rw.inspect_table("public", "orders", depth="deep")
    t_ids = {f.rule_id for f in t_rep.findings}
    assert {"TABLE_SKEW", "TABLE_UNSORTED", "STALE_STATISTICS"}.issubset(t_ids)
    assert rw.get_table_distribution("public", "orders")["distkey"] == "customer_id"
    assert rw.get_table_sort_info("public", "orders") is not None
    assert rw.get_table_columns("public", "orders")[0].column_name == "order_id"
    assert rw.list_tables(schema="public")[0]["table_name"] == "orders"

    storage = rw.get_storage_summary()
    assert storage.total_size_gb == 4.0
    assert rw.get_largest_tables()[0].table_name == "orders"

    wl_rep = rw.analyze_workload(hours=24)
    wl_ids = {f.rule_id for f in wl_rep.findings}
    assert {"WORKLOAD_QUEUEING", "QUERY_FAILURE_SPIKE", "HIGH_CPU"}.issubset(wl_ids)
    assert len(rw.get_wlm_metrics()) == 1
