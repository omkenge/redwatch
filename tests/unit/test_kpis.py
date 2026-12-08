"""Unit tests for built-in and developer-registered KPIs."""

from __future__ import annotations

import pytest

from redwatch import (
    KPI_CATALOG,
    ConfigurationError,
    KpiDefinition,
    MetricUnit,
    list_kpis,
    register_kpi,
)
from redwatch.kpis import compute_kpis


def test_kpi_catalog_filtering_and_edge_cases() -> None:
    assert len(list_kpis()) >= 15
    assert len(list_kpis(audience="vp")) >= 5
    assert len(list_kpis(audience="data_engineering")) >= 5
    assert len(list_kpis(audience="finops")) >= 4

    # Empty / zero row handles division by zero gracefully
    empty = compute_kpis({})
    assert empty["query_sla_compliance_pct"].value == 100.0
    assert empty["query_success_rate_pct"].value == 100.0
    assert empty["queue_wait_ratio_pct"].value == 0.0
    assert empty["etl_failure_rate_pct"].value == 0.0
    assert empty["spill_query_ratio_pct"].value == 0.0


def test_developer_can_register_custom_python_kpi() -> None:
    custom_name = "test_developer_kpi"
    KPI_CATALOG.pop(custom_name, None)
    try:
        register_kpi(
            KpiDefinition(
                name=custom_name,
                unit=MetricUnit.COUNT,
                audience=("developer",),
                description="Developer custom KPI",
                compute=lambda row, _: float(row.get("select_queries", 0)) * 2.0,
            )
        )
        res = compute_kpis({"select_queries": 12}, names=[custom_name])
        assert res[custom_name].value == 24.0

        with pytest.raises(ConfigurationError, match="already registered"):
            register_kpi(
                KpiDefinition(
                    name=custom_name,
                    unit=MetricUnit.COUNT,
                    audience=("developer",),
                    description="Duplicate",
                    compute=lambda _r, _c: 0.0,
                )
            )
    finally:
        KPI_CATALOG.pop(custom_name, None)
