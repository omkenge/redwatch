"""Optional integration tests executed only when REDWATCH_RUN_INTEGRATION=1."""

from __future__ import annotations

import os

import pytest

from redwatch.config import load_config
from redwatch.runtime import build_monitoring_engine

pytestmark = pytest.mark.integration


@pytest.mark.skipif(
    os.environ.get("REDWATCH_RUN_INTEGRATION") != "1",
    reason=(
        "Set REDWATCH_RUN_INTEGRATION=1 and configure REDWATCH_CONFIG_PATH "
        "to run live AWS tests."
    ),
)
def test_live_redshift_collection_and_export() -> None:
    cfg = load_config(os.environ.get("REDWATCH_CONFIG_PATH"))
    engine = build_monitoring_engine(cfg)
    summary = engine.run_once(collectors=["storage", "query_performance", "workload"], force=True)
    assert summary.total_records_collected > 0
