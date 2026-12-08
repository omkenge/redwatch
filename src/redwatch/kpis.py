"""Built-in Redshift KPI catalog and extensible developer KPI registry."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from redwatch.errors import ConfigurationError
from redwatch.models import KpiResult, MetricUnit

_BYTES_PER_GB = 1024.0**3
_BYTES_PER_TB = 1024.0**4


@dataclass(frozen=True)
class KpiDefinition:
    """Definition of a Redshift KPI callable via RedWatchClient."""

    name: str
    unit: MetricUnit
    audience: tuple[str, ...]
    description: str
    compute: Callable[[dict[str, Any], float], float]


def _f(row: dict[str, Any], key: str) -> float:
    return float(row.get(key) or 0.0)


def _sla_compliance(row: dict[str, Any], _: float) -> float:
    completed = _f(row, "completed_queries")
    return 100.0 if completed <= 0 else round((_f(row, "sla_met_queries") / completed) * 100.0, 4)


def _success_rate(row: dict[str, Any], _: float) -> float:
    total = _f(row, "total_finished_queries")
    return 100.0 if total <= 0 else round((_f(row, "completed_queries") / total) * 100.0, 4)


def _queue_wait_ratio(row: dict[str, Any], _: float) -> float:
    elapsed = _f(row, "total_elapsed_us")
    return 0.0 if elapsed <= 0 else round((_f(row, "total_queue_us") / elapsed) * 100.0, 4)


def _etl_failure_rate(row: dict[str, Any], _: float) -> float:
    etl_total = _f(row, "etl_queries")
    return 0.0 if etl_total <= 0 else round((_f(row, "etl_failed_queries") / etl_total) * 100.0, 4)


def _spill_ratio(row: dict[str, Any], _: float) -> float:
    total = _f(row, "total_finished_queries")
    return 0.0 if total <= 0 else round((_f(row, "spill_queries") / total) * 100.0, 4)


BUILTIN_KPIS: tuple[KpiDefinition, ...] = (
    KpiDefinition(
        name="query_sla_compliance_pct",
        unit=MetricUnit.PERCENT,
        audience=("vp", "data_engineering"),
        description="Percentage of completed queries finishing within configured SLA seconds.",
        compute=_sla_compliance,
    ),
    KpiDefinition(
        name="query_success_rate_pct",
        unit=MetricUnit.PERCENT,
        audience=("vp", "dba"),
        description="Percentage of finished queries completing without failure or cancellation.",
        compute=_success_rate,
    ),
    KpiDefinition(
        name="p95_query_execution_seconds",
        unit=MetricUnit.SECONDS,
        audience=("vp", "data_engineering"),
        description="95th percentile query execution latency in seconds.",
        compute=lambda r, _: round(_f(r, "p95_execution_seconds"), 4),
    ),
    KpiDefinition(
        name="p99_query_execution_seconds",
        unit=MetricUnit.SECONDS,
        audience=("data_engineering", "dba"),
        description="99th percentile tail query execution latency in seconds.",
        compute=lambda r, _: round(_f(r, "p99_execution_seconds"), 4),
    ),
    KpiDefinition(
        name="queue_wait_ratio_pct",
        unit=MetricUnit.PERCENT,
        audience=("data_engineering", "dba"),
        description="Share of elapsed query time spent waiting in WLM/concurrency queues.",
        compute=_queue_wait_ratio,
    ),
    KpiDefinition(
        name="etl_pipeline_queries_count",
        unit=MetricUnit.COUNT,
        audience=("data_engineering",),
        description=(
            "Count of ETL/DML pipeline queries (COPY, UNLOAD, INSERT, UPDATE, DELETE, MERGE, CTAS)."
        ),
        compute=lambda r, _: _f(r, "etl_queries"),
    ),
    KpiDefinition(
        name="etl_avg_duration_seconds",
        unit=MetricUnit.SECONDS,
        audience=("data_engineering",),
        description="Average execution duration of ETL/DML pipeline queries.",
        compute=lambda r, _: round(_f(r, "etl_avg_duration_seconds"), 4),
    ),
    KpiDefinition(
        name="etl_failure_rate_pct",
        unit=MetricUnit.PERCENT,
        audience=("vp", "data_engineering"),
        description="Failure rate percentage for ETL/pipeline queries.",
        compute=_etl_failure_rate,
    ),
    KpiDefinition(
        name="bi_select_queries_count",
        unit=MetricUnit.COUNT,
        audience=("vp", "data_engineering"),
        description="Analytical SELECT query count in the lookback window.",
        compute=lambda r, _: _f(r, "select_queries"),
    ),
    KpiDefinition(
        name="active_distinct_users_count",
        unit=MetricUnit.COUNT,
        audience=("vp", "finops"),
        description="Distinct database users executing queries in the window.",
        compute=lambda r, _: _f(r, "active_distinct_users"),
    ),
    KpiDefinition(
        name="spill_query_ratio_pct",
        unit=MetricUnit.PERCENT,
        audience=("data_engineering", "dba"),
        description="Percentage of finished queries spilling intermediate results to disk.",
        compute=_spill_ratio,
    ),
    KpiDefinition(
        name="zero_row_heavy_scan_queries_count",
        unit=MetricUnit.COUNT,
        audience=("data_engineering", "finops"),
        description="Queries scanning >= threshold MB that returned zero rows.",
        compute=lambda r, _: _f(r, "zero_row_heavy_scan_queries"),
    ),
    KpiDefinition(
        name="total_data_scanned_tb",
        unit=MetricUnit.COUNT,
        audience=("vp", "finops"),
        description="Total terabytes scanned across finished queries.",
        compute=lambda r, _: round(_f(r, "total_scan_bytes") / _BYTES_PER_TB, 6),
    ),
    KpiDefinition(
        name="wasted_scan_gb",
        unit=MetricUnit.GIGABYTES,
        audience=("vp", "finops"),
        description="Gigabytes scanned by failed or cancelled queries (wasted compute).",
        compute=lambda r, _: round(_f(r, "wasted_scan_bytes") / _BYTES_PER_GB, 4),
    ),
    KpiDefinition(
        name="estimated_query_scan_cost_usd",
        unit=MetricUnit.NONE,
        audience=("vp", "finops"),
        description="Estimated compute scan cost (USD) based on configured $/TB rate.",
        compute=lambda r, cost_per_tb: round(
            (_f(r, "total_scan_bytes") / _BYTES_PER_TB) * cost_per_tb, 4
        ),
    ),
)

KPI_CATALOG: dict[str, KpiDefinition] = {kpi.name: kpi for kpi in BUILTIN_KPIS}


def register_kpi(definition: KpiDefinition, *, overwrite: bool = False) -> None:
    """Register a developer-defined KPI into the runtime KPI catalog."""
    if definition.name in KPI_CATALOG and not overwrite:
        raise ConfigurationError(f"KPI '{definition.name}' is already registered")
    KPI_CATALOG[definition.name] = definition


def list_kpis(*, audience: str | None = None) -> list[KpiDefinition]:
    """List built-in/registered KPIs, optionally filtered by audience."""
    items = list(KPI_CATALOG.values())
    if audience:
        tag = audience.strip().lower()
        items = [kpi for kpi in items if tag in kpi.audience]
    return items


def compute_kpis(
    row: dict[str, Any],
    *,
    names: Sequence[str] | None = None,
    audience: str | None = None,
    cost_per_tb_scanned_usd: float = 5.0,
) -> dict[str, KpiResult]:
    """Compute selected KPIs from a raw sql/kpi.sql summary row."""
    allowed_names: set[str] | None = None
    if names is not None:
        allowed_names = {n.strip() for n in names if n.strip()}
        unknown = sorted(n for n in allowed_names if n not in KPI_CATALOG)
        if unknown:
            raise ConfigurationError(
                f"Unknown KPI name(s): {', '.join(unknown)}. "
                f"Available: {', '.join(sorted(KPI_CATALOG))}"
            )

    audience_filter = audience.strip().lower() if audience else None
    results: dict[str, KpiResult] = {}
    for kpi_name, kpi_def in KPI_CATALOG.items():
        if allowed_names is not None and kpi_name not in allowed_names:
            continue
        if audience_filter and audience_filter not in kpi_def.audience:
            continue
        results[kpi_name] = KpiResult(
            name=kpi_name,
            value=kpi_def.compute(row, cost_per_tb_scanned_usd),
            unit=kpi_def.unit,
            audience=kpi_def.audience,
            description=kpi_def.description,
            source="builtin",
        )
    return results
