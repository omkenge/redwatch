"""Unit tests for the RedWatchClient Python SDK."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from redwatch import (
    ConfigurationError,
    MetricUnit,
    RedWatchClient,
    UnsafeSqlError,
)

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


class _FakeDataApiClient:
    def __init__(self, responses_by_stmt: dict[str, dict[str, Any]]) -> None:
        self._responses = responses_by_stmt
        self.executed: list[dict[str, Any]] = []
        self._stmt_map: dict[str, str] = {}
        self._counter = 0

    def execute_statement(self, **kwargs: Any) -> dict[str, Any]:
        self.executed.append(kwargs)
        self._counter += 1
        stmt_id = f"stmt-{self._counter}"
        self._stmt_map[stmt_id] = str(kwargs.get("StatementName", "default"))
        return {"Id": stmt_id}

    def describe_statement(self, **kwargs: Any) -> dict[str, Any]:
        return {"Status": "FINISHED", "HasResultSet": True}

    def get_statement_result(self, **kwargs: Any) -> dict[str, Any]:
        name = self._stmt_map[kwargs["Id"]]
        return self._responses[name]


def _field(val: Any) -> dict[str, Any]:
    if val is None:
        return {"isNull": True}
    if isinstance(val, bool):
        return {"booleanValue": val}
    if isinstance(val, int):
        return {"longValue": val}
    if isinstance(val, float):
        return {"doubleValue": val}
    return {"stringValue": str(val)}


def _result(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {"ColumnMetadata": [], "Records": []}
    cols = list(rows[0].keys())
    return {
        "ColumnMetadata": [{"label": c} for c in cols],
        "Records": [[_field(row[c]) for c in cols] for row in rows],
    }


def test_client_kpis_and_custom_kpi() -> None:
    tb = 1024**4
    gb = 1024**3
    fake_api = _FakeDataApiClient(
        {
            "redwatch-ping": _result([{"ok": 1}]),
            "redwatch-kpi": _result(
                [
                    {
                        "total_finished_queries": 100,
                        "completed_queries": 95,
                        "unsuccessful_queries": 5,
                        "sla_met_queries": 88,
                        "p95_execution_seconds": 24.5,
                        "p99_execution_seconds": 61.2,
                        "total_queue_us": 150_000_000,
                        "total_elapsed_us": 1_000_000_000,
                        "etl_queries": 20,
                        "etl_failed_queries": 2,
                        "etl_avg_duration_seconds": 45.0,
                        "select_queries": 80,
                        "active_distinct_users": 14,
                        "spill_queries": 10,
                        "zero_row_heavy_scan_queries": 3,
                        "total_scan_bytes": 2 * tb,
                        "wasted_scan_bytes": 50 * gb,
                    }
                ]
            ),
            "redwatch-custom-bi_1h": _result([{"kpi_value": 42}]),
        }
    )

    rw = RedWatchClient.provisioned(
        cluster_identifier="prod-rs",
        database="dev",
        db_user="redwatch_monitor",
        region="ap-south-1",
        sql_dir=SQL_DIR,
        client=fake_api,
    )
    assert rw.ping() is True

    all_kpis = rw.get_kpis()
    assert len(all_kpis) == 15
    assert all_kpis["query_sla_compliance_pct"].value == pytest.approx(92.6316)

    single = rw.get_kpi("wasted_scan_gb")
    assert single.value == pytest.approx(50.0)
    assert single.unit == MetricUnit.GIGABYTES

    vp_only = rw.get_kpis(audience="vp")
    assert "query_sla_compliance_pct" in vp_only
    assert "spill_query_ratio_pct" not in vp_only

    custom = rw.run_custom_kpi(
        "bi_1h",
        "SELECT COUNT(*) AS kpi_value FROM sys_query_history WHERE query_type = 'SELECT'",
        unit="Count",
    )
    assert custom.value == 42.0
    assert custom.source == "custom"

    with pytest.raises(ConfigurationError, match="Unknown KPI"):
        rw.get_kpi("non_existent_kpi")
    with pytest.raises(UnsafeSqlError):
        rw.run_custom_kpi("bad", "DELETE FROM sys_query_history")


def test_client_metadata_methods_serverless() -> None:
    fake_api = _FakeDataApiClient(
        {
            "redwatch-storage": _result(
                [
                    {
                        "database_name": "dev",
                        "schema_name": "sales",
                        "table_id": 10,
                        "table_name": "orders",
                        "size_mb": 2048,
                        "row_count": 5000,
                        "pct_used": 12.5,
                    }
                ]
            ),
            "redwatch-table-health": _result(
                [
                    {
                        "database_name": "dev",
                        "schema_name": "public",
                        "table_name": "events",
                        "size_mb": 4096,
                        "unsorted_pct": 35.0,
                        "stats_off_pct": 15.0,
                        "skew_rows": 4.2,
                        "diststyle": "KEY(id)",
                        "sortkey1": "ts",
                    }
                ]
            ),
            "redwatch-slow-queries": _result(
                [
                    {
                        "query_id": 99,
                        "database_name": "dev",
                        "user_id": 1,
                        "query_type": "SELECT",
                        "status": "completed",
                        "execution_seconds": 120.0,
                        "queue_seconds": 2.0,
                        "elapsed_seconds": 122.0,
                        "returned_rows": 10,
                        "returned_bytes": 1024,
                        "query_text": "SELECT * FROM users WHERE secret = 'my-secret'",
                    }
                ]
            ),
            "redwatch-query-resources": _result(
                [
                    {
                        "query_id": 99,
                        "database_name": "dev",
                        "user_id": 1,
                        "query_type": "SELECT",
                        "status": "completed",
                        "scan_bytes": 10 * 1024 * 1024,
                        "blocks_read": 50,
                        "blocks_write": 10,
                        "spilled_local_blocks": 25,
                        "spilled_remote_blocks": 5,
                        "is_diskbased": 1,
                    }
                ]
            ),
            "redwatch-workload": _result(
                [
                    {
                        "active_queries": 3,
                        "queued_queries": 1,
                        "completed_queries": 18,
                        "failed_queries": 2,
                        "cancelled_queries": 0,
                        "total_queries": 20,
                        "avg_queue_seconds": 1.25,
                    }
                ]
            ),
            "redwatch-active-sessions": _result([{"active_sessions": 7}]),
        }
    )

    rw = RedWatchClient.serverless(
        workgroup_name="analytics-wg",
        database="dev",
        region="us-east-1",
        sql_dir=SQL_DIR,
        client=fake_api,
    )

    storage = rw.get_storage_metadata(top_n_tables=10)
    assert storage.total_storage_gb == pytest.approx(2.0)
    assert storage.tables[0].table_name == "orders"

    health = rw.get_table_health()
    assert health[0].needs_vacuum is True
    assert health[0].needs_analyze is True

    slow = rw.get_slow_queries()
    assert slow[0].execution_seconds == 120.0
    assert "my-secret" not in slow[0].query_text

    res = rw.get_query_resources()
    assert res[0].scan_mb == 10.0
    assert res[0].spill_mb == 30.0
    assert res[0].is_diskbased is True

    wl = rw.get_workload_summary(lookback_minutes=10)
    assert wl.throughput_per_min == 2.0
    assert wl.failure_rate_pct == 10.0

    assert rw.get_active_sessions() == 7
    assert len(RedWatchClient.available_kpis()) == 15
