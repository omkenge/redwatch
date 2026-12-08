"""KpiCollector: VP, Data Engineering, DBA, FinOps, and developer-customizable KPIs."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from redwatch.collectors.base import SqlCollectorBase
from redwatch.connectors.sql_loader import validate_read_only_sql
from redwatch.core.interfaces import CollectorContext
from redwatch.core.models import MetricRecord, MetricUnit, RecordType
from redwatch.utils.errors import CollectorError
from redwatch.utils.logging import get_logger

logger = get_logger("collectors.kpi")

_BYTES_PER_GB = 1024.0**3
_BYTES_PER_TB = 1024.0**4


@dataclass(frozen=True)
class KpiDefinition:
    """Metadata and computation hook for a built-in Redshift KPI."""

    name: str
    unit: MetricUnit
    audience: tuple[str, ...]
    description: str
    compute: Callable[[dict[str, Any], dict[str, Any]], float]


def _f(row: dict[str, Any], key: str) -> float:
    return float(row.get(key) or 0.0)


def _compute_sla_compliance(row: dict[str, Any], _settings: dict[str, Any]) -> float:
    completed = _f(row, "completed_queries")
    if completed <= 0:
        return 100.0
    return round((_f(row, "sla_met_queries") / completed) * 100.0, 4)


def _compute_success_rate(row: dict[str, Any], _settings: dict[str, Any]) -> float:
    total = _f(row, "total_finished_queries")
    if total <= 0:
        return 100.0
    return round((_f(row, "completed_queries") / total) * 100.0, 4)


def _compute_queue_wait_ratio(row: dict[str, Any], _settings: dict[str, Any]) -> float:
    elapsed = _f(row, "total_elapsed_us")
    if elapsed <= 0:
        return 0.0
    return round((_f(row, "total_queue_us") / elapsed) * 100.0, 4)


def _compute_etl_failure_rate(row: dict[str, Any], _settings: dict[str, Any]) -> float:
    etl_total = _f(row, "etl_queries")
    if etl_total <= 0:
        return 0.0
    return round((_f(row, "etl_failed_queries") / etl_total) * 100.0, 4)


def _compute_spill_ratio(row: dict[str, Any], _settings: dict[str, Any]) -> float:
    total = _f(row, "total_finished_queries")
    if total <= 0:
        return 0.0
    return round((_f(row, "spill_queries") / total) * 100.0, 4)


def _compute_scanned_tb(row: dict[str, Any], _settings: dict[str, Any]) -> float:
    return round(_f(row, "total_scan_bytes") / _BYTES_PER_TB, 6)


def _compute_wasted_scan_gb(row: dict[str, Any], _settings: dict[str, Any]) -> float:
    return round(_f(row, "wasted_scan_bytes") / _BYTES_PER_GB, 4)


def _compute_estimated_scan_cost(row: dict[str, Any], settings: dict[str, Any]) -> float:
    cost_per_tb = float(settings.get("cost_per_tb_scanned_usd", 5.0))
    scanned_tb = _f(row, "total_scan_bytes") / _BYTES_PER_TB
    return round(scanned_tb * cost_per_tb, 4)


BUILTIN_KPIS: tuple[KpiDefinition, ...] = (
    KpiDefinition(
        name="query_sla_compliance_pct",
        unit=MetricUnit.PERCENT,
        audience=("vp", "data_engineering"),
        description="Percentage of completed queries finishing within configured SLA seconds.",
        compute=_compute_sla_compliance,
    ),
    KpiDefinition(
        name="query_success_rate_pct",
        unit=MetricUnit.PERCENT,
        audience=("vp", "dba"),
        description="Percentage of finished queries completing without failure or cancellation.",
        compute=_compute_success_rate,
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
        description="Share of total elapsed query time spent waiting in WLM/concurrency queues.",
        compute=_compute_queue_wait_ratio,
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
        compute=_compute_etl_failure_rate,
    ),
    KpiDefinition(
        name="bi_select_queries_count",
        unit=MetricUnit.COUNT,
        audience=("vp", "data_engineering"),
        description="Total analytical SELECT queries executed in the window.",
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
        description="Percentage of finished queries that spilled intermediate results to disk.",
        compute=_compute_spill_ratio,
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
        compute=_compute_scanned_tb,
    ),
    KpiDefinition(
        name="wasted_scan_gb",
        unit=MetricUnit.GIGABYTES,
        audience=("vp", "finops"),
        description="Gigabytes scanned by failed or cancelled queries (wasted compute).",
        compute=_compute_wasted_scan_gb,
    ),
    KpiDefinition(
        name="estimated_query_scan_cost_usd",
        unit=MetricUnit.NONE,
        audience=("vp", "finops"),
        description="Estimated compute scan cost (USD) based on configured $/TB rate.",
        compute=_compute_estimated_scan_cost,
    ),
)

KPI_CATALOG: dict[str, KpiDefinition] = {kpi.name: kpi for kpi in BUILTIN_KPIS}


def register_kpi(definition: KpiDefinition, *, overwrite: bool = False) -> None:
    """Allow developers to programmatically register a custom built-in KPI."""
    if definition.name in KPI_CATALOG and not overwrite:
        raise CollectorError(f"KPI '{definition.name}' is already registered")
    KPI_CATALOG[definition.name] = definition


def list_kpi_catalog(*, audience: str | None = None) -> list[KpiDefinition]:
    """List available KPI definitions, optionally filtered by target audience."""
    items = list(KPI_CATALOG.values())
    if audience:
        target = audience.strip().lower()
        items = [k for k in items if target in k.audience]
    return items


class KpiCollector(SqlCollectorBase):
    """Collects VP, Data Engineering, DBA, FinOps, and developer-defined Redshift KPIs."""

    name = "kpi"
    version = "1.0.0"
    required_permissions = (
        "redshift-data:ExecuteStatement",
        "redshift-data:DescribeStatement",
        "redshift-data:GetStatementResult",
        "SQL: SELECT ON sys_query_history, sys_query_detail",
    )

    def _run_custom_kpis(self, context: CollectorContext) -> list[dict[str, Any]]:
        custom_defs = context.settings.get("custom_kpis") or []
        lookback = max(1, int(context.settings.get("lookback_minutes", 60)))
        sla_seconds = max(1, int(round(float(context.settings.get("sla_seconds", 30.0)))))
        raw_scan_mb = float(context.settings.get("high_scan_mb_threshold", 100.0))
        high_scan_mb = max(1, int(round(raw_scan_mb)))
        timeout = float(context.settings.get("query_timeout_seconds", 60.0))

        custom_results: list[dict[str, Any]] = []
        for item in custom_defs:
            if not isinstance(item, dict):
                continue
            kpi_name = str(item.get("name", "")).strip()
            raw_sql = str(item.get("sql", "")).strip()
            if not kpi_name or not raw_sql:
                continue
            try:
                rendered_sql = raw_sql.format(
                    lookback_minutes=lookback,
                    sla_seconds=sla_seconds,
                    high_scan_mb_threshold=high_scan_mb,
                )
            except KeyError as exc:
                raise CollectorError(
                    f"Unknown template variable {exc} in custom KPI '{kpi_name}'"
                ) from exc

            validate_read_only_sql(rendered_sql)
            res = self._connector.run_query(
                rendered_sql,
                statement_name=f"redwatch-kpi-{kpi_name}",
                timeout_seconds=timeout,
            )
            value = 0.0
            if res.rows:
                first_row = res.rows[0]
                if "kpi_value" in first_row:
                    value = float(first_row["kpi_value"] or 0.0)
                elif first_row:
                    first_val = next(iter(first_row.values()))
                    value = float(first_val or 0.0)
            custom_results.append(
                {
                    "name": kpi_name,
                    "value": round(value, 4),
                    "unit": item.get("unit", MetricUnit.NONE.value),
                    "audience": item.get("audience", "developer"),
                    "description": item.get("description", ""),
                }
            )
        return custom_results

    def collect(self, context: CollectorContext) -> list[dict[str, Any]]:
        lookback = max(1, int(context.settings.get("lookback_minutes", 60)))
        sla_us = max(1, int(round(float(context.settings.get("sla_seconds", 30.0)) * 1_000_000)))
        raw_scan_mb = float(context.settings.get("high_scan_mb_threshold", 100.0))
        high_scan_bytes = max(1, int(round(raw_scan_mb * 1024 * 1024)))

        rows = self._run_capability_sql(
            context,
            params={
                "lookback_minutes": lookback,
                "sla_us": sla_us,
                "high_scan_bytes": high_scan_bytes,
            },
        )
        base_row = dict(rows[0]) if rows else {}
        custom_results = self._run_custom_kpis(context)
        return [{"builtin_row": base_row, "custom_results": custom_results}]

    def transform(
        self,
        raw_data: list[dict[str, Any]],
        context: CollectorContext,
    ) -> list[MetricRecord]:
        now = datetime.now(UTC)
        payload = raw_data[0] if raw_data else {}
        base_row: dict[str, Any] = payload.get("builtin_row", payload)
        custom_results: list[dict[str, Any]] = payload.get("custom_results", [])

        enabled_cfg = context.settings.get("enabled_kpis") or []
        selected: set[str] | None = None
        if enabled_cfg and "all" not in {str(x).strip().lower() for x in enabled_cfg}:
            selected = {str(x).strip() for x in enabled_cfg if str(x).strip()}

        records: list[MetricRecord] = []
        for kpi_name, kpi_def in KPI_CATALOG.items():
            if selected is not None and kpi_name not in selected:
                continue
            val = kpi_def.compute(base_row, context.settings)
            records.append(
                self.make_record(
                    context,
                    metric_name=kpi_name,
                    metric_value=val,
                    unit=kpi_def.unit,
                    timestamp=now,
                    metadata={
                        "kpi_source": "builtin",
                        "audience": list(kpi_def.audience),
                        "description": kpi_def.description,
                    },
                    record_type=RecordType.METRIC,
                )
            )

        for custom in custom_results:
            unit_str = str(custom.get("unit", MetricUnit.NONE.value))
            try:
                unit = MetricUnit(unit_str)
            except ValueError:
                unit = MetricUnit.NONE
            records.append(
                self.make_record(
                    context,
                    metric_name=str(custom["name"]),
                    metric_value=float(custom["value"]),
                    unit=unit,
                    timestamp=now,
                    metadata={
                        "kpi_source": "custom",
                        "audience": [str(custom.get("audience", "developer"))],
                        "description": str(custom.get("description", "")),
                    },
                    record_type=RecordType.METRIC,
                )
            )

        return records
