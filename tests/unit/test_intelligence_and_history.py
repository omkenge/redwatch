"""Unit tests for rules, history stores, historical comparisons, and exporters."""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest
from tests.unit.test_collectors_and_analysis import _build_mock_watch

from redwatch import (
    Finding,
    HistoryStoreError,
    OptionalDependencyError,
    RedshiftWatch,
    RuleContext,
    RuleThresholdConfig,
    Severity,
    export_json,
    export_parquet,
)


@dataclass
class _CustomZeroRowsRule:
    rule_id: str = "CUSTOM_RULE"
    rule_name: str = "Custom Rule"
    description: str = "Test custom rule"
    category: str = "workload"
    severity: Severity = Severity.LOW

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        return [
            Finding(
                rule_id=self.rule_id,
                rule_name=self.rule_name,
                category=self.category,
                severity=self.severity,
                title="Custom triggered",
                description="Triggered by test",
                recommendation="No action needed",
            )
        ]


def test_rules_configuration_custom_rule_and_anomalies() -> None:
    rw = _build_mock_watch()
    rw.configure_rules({"slow_query": {"enabled": True, "threshold_seconds": 120.0}})
    rw.register_rule(_CustomZeroRowsRule())
    report = rw.detect_anomalies(hours=24)
    rule_ids = {f.rule_id for f in report.findings}
    assert "SLOW_QUERY" in rule_ids
    assert "CUSTOM_RULE" in rule_ids
    assert report.health_score is not None
    assert 0.0 <= report.health_score.overall_score <= 100.0
    assert len(report.root_causes) >= 1


def test_sqlite_history_store_snapshot_growth_and_comparison(tmp_path: Path) -> None:
    db_file = tmp_path / "history.db"
    base = _build_mock_watch()

    # Without history store, history APIs raise HistoryStoreError
    with pytest.raises(HistoryStoreError):
        base.get_storage_trends()

    rw = RedshiftWatch(
        config=base.config.model_copy(update={"history_store": f"sqlite:///{db_file}"}),
        connection=base._conn,
    )
    assert rw.history is not None

    # Seed baseline observations 3 days ago
    three_days_ago = datetime.now(timezone.utc) - timedelta(days=3)
    rw.history.record_query_run(
        query_id=12345, execution_seconds=30.0, queue_seconds=1.0, recorded_at=three_days_ago
    )
    rw.history.record_table_size(
        table_fqn="public.orders", size_mb=1024.0, row_count=2_000_000, recorded_at=three_days_ago
    )

    written = rw.record_snapshot(hours=24)
    assert written >= 2

    cmp = rw.compare_query_performance(12345, current_window="24h", baseline_window="7d")
    assert cmp.regressed is True
    assert cmp.regression_ratio is not None and cmp.regression_ratio > 1.5

    growth = rw.get_table_growth("public", "orders", hours=168)
    assert len(growth) == 2
    assert len(rw.get_storage_trends(hours=168)) == 1

    # Anomaly detection picks up TABLE_GROWTH_ANOMALY & QUERY_REGRESSION from history
    report = rw.detect_anomalies(hours=24)
    rule_ids = {f.rule_id for f in report.findings}
    assert "TABLE_GROWTH_ANOMALY" in rule_ids
    assert "QUERY_REGRESSION" in rule_ids
    rw.close()
    base.close()


def test_exporters_json_parquet_and_optional_pandas(tmp_path: Path) -> None:
    rw = _build_mock_watch()
    report = rw.detect_anomalies(hours=24)

    json_file = tmp_path / "report.json"
    rendered = export_json(report, path=json_file)
    assert json.loads(rendered)["summary"] == report.summary
    assert json_file.exists()

    pq_file = tmp_path / "findings.parquet"
    raw_bytes = export_parquet(report.findings, path=pq_file)
    table = pq.read_table(io.BytesIO(raw_bytes))
    assert table.num_rows == len(report.findings)

    # If pandas is not installed, to_dataframe raises OptionalDependencyError
    try:
        df: Any = report.to_dataframe()
        assert len(df) == len(report.findings)
    except OptionalDependencyError:
        pass
