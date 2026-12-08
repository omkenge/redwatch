"""Unit tests for KpiCollector, custom developer KPIs, CLI kpis command, and dashboards."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from redwatch.cli import app
from redwatch.collectors import KPI_CATALOG, KpiCollector, list_kpi_catalog
from redwatch.config import load_config_from_dict
from redwatch.core.interfaces import CollectorContext, QueryExecutionResult, RedshiftConnector
from redwatch.core.models import RecordType
from redwatch.dashboard import build_cloudwatch_dashboard
from redwatch.types import RedshiftDeploymentType
from redwatch.utils.errors import ConfigurationError

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"
runner = CliRunner()


class _FakeKpiConnector(RedshiftConnector):
    def __init__(self, rows_by_stmt: dict[str, list[dict[str, Any]]]) -> None:
        self._rows_by_stmt = rows_by_stmt
        self.queries_run: list[tuple[str | None, str]] = []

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
        self.queries_run.append((statement_name, sql))
        return statement_name or "stmt-kpi"

    def get_query_status(self, statement_id: str) -> dict[str, Any]:
        return {"Status": "FINISHED"}

    def fetch_results(self, statement_id: str) -> QueryExecutionResult:
        rows = self._rows_by_stmt.get(statement_id, [])
        return QueryExecutionResult(
            statement_id=statement_id, columns=[], rows=rows, total_rows=len(rows)
        )

    def close(self) -> None:
        return None


def _sample_kpi_row() -> dict[str, Any]:
    tb = 1024**4
    gb = 1024**3
    return {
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


def test_kpi_collector_emits_all_vp_de_finops_kpis() -> None:
    conn = _FakeKpiConnector({"redwatch-kpi": [_sample_kpi_row()]})
    collector = KpiCollector(conn, sql_dir=SQL_DIR)
    ctx = CollectorContext(
        cluster_id="prod-rs",
        database="dev",
        region="ap-south-1",
        deployment_type=RedshiftDeploymentType.PROVISIONED,
        environment="production",
        settings={
            "lookback_minutes": 60,
            "sla_seconds": 30.0,
            "high_scan_mb_threshold": 100.0,
            "cost_per_tb_scanned_usd": 5.0,
        },
    )
    records = collector.transform(collector.collect(ctx), ctx)
    assert len(records) == len(KPI_CATALOG)
    assert all(r.record_type == RecordType.METRIC for r in records)

    metrics = {r.metric_name: r.metric_value for r in records}
    assert metrics["query_sla_compliance_pct"] == pytest.approx(92.6316)
    assert metrics["query_success_rate_pct"] == pytest.approx(95.0)
    assert metrics["p95_query_execution_seconds"] == pytest.approx(24.5)
    assert metrics["queue_wait_ratio_pct"] == pytest.approx(15.0)
    assert metrics["etl_failure_rate_pct"] == pytest.approx(10.0)
    assert metrics["spill_query_ratio_pct"] == pytest.approx(10.0)
    assert metrics["zero_row_heavy_scan_queries_count"] == pytest.approx(3.0)
    assert metrics["total_data_scanned_tb"] == pytest.approx(2.0)
    assert metrics["wasted_scan_gb"] == pytest.approx(50.0)
    assert metrics["estimated_query_scan_cost_usd"] == pytest.approx(10.0)


def test_developer_can_select_any_kpi_and_define_custom_sql_kpi() -> None:
    conn = _FakeKpiConnector(
        {
            "redwatch-kpi": [_sample_kpi_row()],
            "redwatch-kpi-vip_bi_queries": [{"kpi_value": 42}],
        }
    )
    cfg = load_config_from_dict(
        {
            "aws": {"region": "ap-south-1"},
            "redshift": {
                "type": "serverless",
                "workgroup_name": "analytics-wg",
                "database": "dev",
            },
            "collectors": {
                "kpi": {
                    "enabled": True,
                    "enabled_kpis": ["query_sla_compliance_pct", "wasted_scan_gb"],
                    "custom_kpis": [
                        {
                            "name": "vip_bi_queries",
                            "sql": (
                                "SELECT COUNT(*) AS kpi_value FROM sys_query_history "
                                "WHERE start_time >= "
                                "DATEADD(minute, -{lookback_minutes}, GETDATE())"
                            ),
                            "unit": "Count",
                            "audience": "vp",
                            "description": "BI query count",
                        }
                    ],
                }
            },
        },
        env={},
    )
    collector = KpiCollector(conn, sql_dir=SQL_DIR)
    ctx = CollectorContext(
        cluster_id=cfg.redshift.target_id,
        database=cfg.redshift.database,
        region=cfg.aws.region,
        deployment_type=cfg.redshift.type,
        environment=cfg.project.environment,
        settings=cfg.collectors.kpi.model_dump(),
    )
    records = collector.transform(collector.collect(ctx), ctx)
    names = {r.metric_name for r in records}
    assert names == {"query_sla_compliance_pct", "wasted_scan_gb", "vip_bi_queries"}

    # Dashboard includes selected built-in and custom KPIs
    dash = build_cloudwatch_dashboard(cfg)
    dumped = json.dumps(dash)
    assert "vip_bi_queries" in dumped
    assert "query_sla_compliance_pct" in dumped

    # Disabled KPI collector renders unavailable notice
    cfg.collectors.kpi.enabled = False
    disabled_dash = build_cloudwatch_dashboard(cfg)
    assert "Collector `kpi` is disabled" in json.dumps(disabled_dash)


def test_custom_kpi_rejects_unsafe_sql_and_env_override_works() -> None:
    with pytest.raises(ConfigurationError, match="non-read-only"):
        load_config_from_dict(
            {
                "redshift": {"type": "serverless", "workgroup_name": "wg1"},
                "collectors": {
                    "kpi": {
                        "custom_kpis": [
                            {"name": "bad_kpi", "sql": "DELETE FROM sys_query_history"}
                        ]
                    }
                },
            },
            env={},
        )

    cfg = load_config_from_dict(
        {"redshift": {"type": "serverless", "workgroup_name": "wg1"}},
        env={
            "REDWATCH_ENABLED_KPIS": "query_sla_compliance_pct,queue_wait_ratio_pct",
            "REDWATCH_KPI_SLA_SECONDS": "15.5",
            "REDWATCH_KPI_COST_PER_TB_USD": "6.25",
        },
    )
    assert cfg.collectors.kpi.enabled_kpis == ["query_sla_compliance_pct", "queue_wait_ratio_pct"]
    assert cfg.collectors.kpi.sla_seconds == pytest.approx(15.5)
    assert cfg.collectors.kpi.cost_per_tb_scanned_usd == pytest.approx(6.25)


def test_cli_kpis_list_and_configure_kpis(tmp_path: Path) -> None:
    assert len(list_kpi_catalog(audience="vp")) >= 5

    cfg_path = tmp_path / "redwatch.yaml"
    runner.invoke(
        app,
        [
            "init",
            "--output",
            str(cfg_path),
            "--region",
            "ap-south-1",
            "--type",
            "serverless",
            "--target-id",
            "analytics-wg",
            "--non-interactive",
        ],
    )
    res_cfg = runner.invoke(
        app,
        [
            "configure",
            "--config",
            str(cfg_path),
            "--kpis",
            "query_sla_compliance_pct,wasted_scan_gb",
        ],
    )
    assert res_cfg.exit_code == 0

    res_list = runner.invoke(app, ["kpis", "--config", str(cfg_path), "--audience", "vp"])
    assert res_list.exit_code == 0
    assert "query_sla_compliance_pct" in res_list.stdout
    assert "ENABLED" in res_list.stdout
