"""Unit tests for sessions, locks, alert events, load errors, catalog, and namespaces."""

from __future__ import annotations

from typing import Any

import pytest
from tests.unit.test_collectors_and_analysis import (
    _FakeCloudWatch,
    _FakeRedshiftApi,
    _RoutingDataClient,
)

from redwatch import (
    DeploymentType,
    RedshiftWatch,
    UnsupportedCapabilityError,
    list_supported_modules,
)
from redwatch.config import RedwatchConfig
from redwatch.core.connection import RedshiftConnection
from redwatch.sql import (
    build_active_sessions_sql,
    build_alert_events_sql,
    build_external_tables_sql,
    build_list_databases_sql,
    build_list_schemas_sql,
    build_load_errors_sql,
    build_locks_sql,
    build_user_workload_sql,
    validate_read_only_sql,
)


def _build_extended_watch(*, serverless: bool = False) -> RedshiftWatch:
    def _route(stmt: str) -> list[dict[str, Any]]:
        if stmt == "redwatch-active-sessions":
            if serverless:
                return [
                    {
                        "session_id": 9001,
                        "user_id": 100,
                        "database_name": "dev",
                        "status": "active",
                        "start_time": "2026-12-08T11:00:00Z",
                    }
                ]
            return [
                {
                    "process_id": 4001,
                    "user_name": "etl_writer",
                    "database_name": "analytics",
                    "start_time": "2026-12-08T11:00:00Z",
                    "remotehost": "10.0.1.5",
                    "status": "active",
                }
            ]
        if stmt == "redwatch-locks":
            return [
                {
                    "pid": 4001,
                    "transaction_id": 777,
                    "relation_id": 101,
                    "schema_name": "public",
                    "table_name": "orders",
                    "lock_mode": "AccessExclusiveLock",
                    "granted": True,
                    "user_name": "etl_writer",
                },
                {
                    "pid": 4002,
                    "transaction_id": 778,
                    "relation_id": 101,
                    "schema_name": "public",
                    "table_name": "orders",
                    "lock_mode": "AccessShareLock",
                    "granted": False,
                    "user_name": "bi_reader",
                },
            ]
        if stmt == "redwatch-alert-events":
            return [
                {
                    "query_id": 12345,
                    "event": "Missing statistics",
                    "solution": "Run ANALYZE on public.orders",
                    "event_time": "2026-12-08T10:30:00Z",
                    "slice_count": 4,
                }
            ]
        if stmt == "redwatch-load-errors":
            return [
                {
                    "query_id": 54321,
                    "table_name": "public.orders",
                    "filename": "s3://bucket/orders.csv",
                    "line_number": 42,
                    "colname": "amount",
                    "err_code": 1207,
                    "err_reason": "Invalid digit, Value '.', Pos 2, Type: Integer",
                    "starttime": "2026-12-08T10:15:00Z",
                }
            ]
        if stmt == "redwatch-list-databases":
            return [
                {
                    "database_name": "analytics",
                    "database_owner": "admin",
                    "database_type": "local",
                }
            ]
        if stmt == "redwatch-list-schemas":
            return [
                {
                    "database_name": "analytics",
                    "schema_name": "public",
                    "schema_owner": "admin",
                    "schema_type": "local",
                }
            ]
        if stmt == "redwatch-external-tables":
            return [
                {
                    "schema_name": "spectrum_ext",
                    "table_name": "clickstream",
                    "location": "s3://datalake/clickstream/",
                    "input_format": "org.apache.hadoop.hive.ql.io.parquet.MapredParquetInputFormat",
                    "serialization_lib": "ParquetHiveSerDe",
                }
            ]
        if stmt == "redwatch-user-workload":
            return [
                {
                    "user_id": 100,
                    "database_name": "analytics",
                    "query_count": 42,
                    "failed_count": 3,
                    "avg_execution_seconds": 14.5,
                    "max_execution_seconds": 180.0,
                    "total_scanned_mb": 12288.0,
                    "total_spill_mb": 250.0,
                }
            ]
        if stmt == "redwatch-table-stats":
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
                    "unsorted_pct": 45.0,
                    "stats_off_pct": 28.0,
                    "skew_rows": 5.5,
                    "skew_sortkey1": 1.2,
                    "vacuum_sort_benefit_pct": 15.0,
                }
            ]
        return []

    cfg = RedwatchConfig(
        deployment_type=DeploymentType.SERVERLESS if serverless else DeploymentType.PROVISIONED,
        cluster_identifier=None if serverless else "prod-rs",
        workgroup_name="wg-rs" if serverless else None,
        db_user=None if serverless else "monitor",
        region="ap-south-1",
    )
    conn = RedshiftConnection(
        cfg,
        redshift_data_client=_RoutingDataClient(_route),
        cloudwatch_client=_FakeCloudWatch(),
        redshift_client=_FakeRedshiftApi(),
    )
    return RedshiftWatch(config=cfg, connection=conn)


def test_new_sql_builders_enforce_read_only() -> None:
    builders = [
        build_active_sessions_sql(deployment_type=DeploymentType.PROVISIONED),
        build_active_sessions_sql(deployment_type=DeploymentType.SERVERLESS),
        build_locks_sql(blocking_only=True),
        build_user_workload_sql(hours=24),
        build_alert_events_sql(hours=24),
        build_load_errors_sql(deployment_type=DeploymentType.PROVISIONED),
        build_load_errors_sql(deployment_type=DeploymentType.SERVERLESS),
        build_list_databases_sql(),
        build_list_schemas_sql(database="analytics"),
        build_external_tables_sql(schema="spectrum_ext"),
    ]
    for sql in builders:
        validate_read_only_sql(sql)


def test_sessions_locks_alerts_load_errors_catalog_and_namespaces() -> None:
    rw = _build_extended_watch(serverless=False)
    try:
        assert "sessions" in list_supported_modules()
        assert "diagnostics" in list_supported_modules()
        assert "catalog" in list_supported_modules()

        sessions = rw.sessions.active(limit=20)
        assert len(sessions) == 1
        assert sessions[0].user_name == "etl_writer"

        locks = rw.sessions.locks(blocking_only=False)
        assert len(locks) == 2

        blocking = rw.sessions.blocking_chains()
        assert blocking.metrics["blocking_chains"] == 1
        assert blocking.chains[0].blocker_pid == 4001
        assert blocking.chains[0].waiter_pid == 4002
        assert any(f.rule_id == "BLOCKING_LOCK" for f in blocking.findings)

        alerts = rw.diagnostics.alerts(hours=24)
        assert len(alerts) == 1
        assert alerts[0].event == "Missing statistics"

        load_errs = rw.diagnostics.load_errors(hours=24)
        assert len(load_errs) == 1
        assert load_errs[0].err_code == 1207

        dbs = rw.catalog.databases()
        assert dbs[0].database_name == "analytics"
        assert rw.catalog.schemas(database="analytics")[0]["schema_name"] == "public"
        ext = rw.catalog.external_tables()
        assert ext[0].table_name == "clickstream"

        by_user = rw.workload.by_user(hours=24)
        assert by_user[0].query_count == 42

        plan = rw.diagnostics.maintenance_plan(schema="public")
        action_types = {a.action_type for a in plan.actions}
        assert {"VACUUM", "ANALYZE", "DISTKEY_REVIEW"}.issubset(action_types)
        assert plan.actions[0].priority == "high"
    finally:
        rw.close()


def test_serverless_boundaries_for_locks_and_alerts() -> None:
    rw = _build_extended_watch(serverless=True)
    try:
        sessions = rw.get_active_sessions()
        assert sessions[0].session_id == 9001

        load_errs = rw.get_load_errors(hours=12)
        assert len(load_errs) == 1

        with pytest.raises(UnsupportedCapabilityError):
            rw.get_locks()

        with pytest.raises(UnsupportedCapabilityError):
            rw.get_alert_events()
    finally:
        rw.close()
