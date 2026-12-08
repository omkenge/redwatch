"""Alert events, COPY load errors, database/Spectrum catalog, and maintenance advisor."""

from __future__ import annotations

from typing import Any

from redwatch.collectors.sessions import _parse_ts
from redwatch.config import DeploymentType, RedwatchConfig
from redwatch.core.base import BaseCollector
from redwatch.core.connection import RedshiftConnection
from redwatch.core.models import (
    AlertEventRecord,
    DatabaseSummary,
    ExternalTableInfo,
    Finding,
    LoadErrorRecord,
    MaintenanceAction,
    Severity,
    TableInfo,
)
from redwatch.core.results import MaintenancePlanResult
from redwatch.exceptions import UnsupportedCapabilityError
from redwatch.intelligence import compute_health_score, extract_recommendations
from redwatch.sql import (
    build_alert_events_sql,
    build_external_tables_sql,
    build_list_databases_sql,
    build_list_schemas_sql,
    build_load_errors_sql,
)


class DiagnosticsCollector(BaseCollector):
    """Collects planner alert events, load errors, schemas/databases, and maintenance plans."""

    name = "diagnostics"

    def __init__(self, connection: RedshiftConnection, config: RedwatchConfig) -> None:
        self._conn = connection
        self._config = config

    def get_alert_events(self, *, hours: int = 24, limit: int = 100) -> list[AlertEventRecord]:
        """Return Redshift planner/execution alerts from STL_ALERT_EVENT_LOG (Provisioned)."""
        if self._config.deployment_type == DeploymentType.SERVERLESS:
            raise UnsupportedCapabilityError(
                "STL_ALERT_EVENT_LOG is only exposed on Redshift Provisioned clusters."
            )
        sql = build_alert_events_sql(hours=hours, limit=limit)
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-alert-events")
        return [
            AlertEventRecord(
                query_id=int(r["query_id"]),
                event=str(r.get("event") or ""),
                solution=str(r.get("solution") or ""),
                event_time=_parse_ts(r.get("event_time")),
                slice_count=int(r.get("slice_count") or 1),
            )
            for r in rows
        ]

    def get_load_errors(self, *, hours: int = 24, limit: int = 50) -> list[LoadErrorRecord]:
        """Return COPY / ingestion errors from STL_LOAD_ERRORS or SYS_LOAD_ERROR_DETAIL."""
        sql = build_load_errors_sql(
            deployment_type=self._config.deployment_type, hours=hours, limit=limit
        )
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-load-errors")
        return [
            LoadErrorRecord(
                query_id=int(r["query_id"]),
                table_name=str(r.get("table_name") or ""),
                filename=str(r.get("filename") or ""),
                line_number=(
                    int(r["line_number"]) if r.get("line_number") is not None else None
                ),
                colname=str(r.get("colname") or ""),
                err_code=int(r["err_code"]) if r.get("err_code") is not None else None,
                err_reason=str(r.get("err_reason") or ""),
                starttime=_parse_ts(r.get("starttime")),
            )
            for r in rows
        ]

    def list_databases(self, *, limit: int = 100) -> list[DatabaseSummary]:
        """List accessible Redshift databases via SVV_DATABASES."""
        sql = build_list_databases_sql(limit=limit)
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-list-databases")
        return [
            DatabaseSummary(
                database_name=str(r["database_name"]),
                database_owner=str(r.get("database_owner") or ""),
                database_type=str(r.get("database_type") or ""),
            )
            for r in rows
        ]

    def list_schemas(
        self, *, database: str | None = None, limit: int = 200
    ) -> list[dict[str, Any]]:
        """List schemas from SVV_SCHEMATA."""
        sql = build_list_schemas_sql(database=database, limit=limit)
        return self._conn.execute_read_only(sql, statement_name="redwatch-list-schemas")

    def get_external_tables(
        self, *, schema: str | None = None, limit: int = 200
    ) -> list[ExternalTableInfo]:
        """List Redshift Spectrum external tables via SVV_EXTERNAL_TABLES."""
        sql = build_external_tables_sql(schema=schema, limit=limit)
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-external-tables")
        return [
            ExternalTableInfo(
                schema_name=str(r["schema_name"]),
                table_name=str(r["table_name"]),
                location=str(r.get("location") or ""),
                input_format=str(r.get("input_format") or ""),
                serialization_lib=str(r.get("serialization_lib") or ""),
            )
            for r in rows
        ]

    def build_maintenance_plan(self, tables: list[TableInfo]) -> MaintenancePlanResult:
        """Synthesize prioritized, read-only maintenance recommendations from TableInfo metrics."""
        actions: list[MaintenanceAction] = []
        findings: list[Finding] = []

        for tbl in tables:
            fq = f"{tbl.schema_name}.{tbl.table_name}"
            if tbl.unsorted_pct is not None and tbl.unsorted_pct >= 20.0:
                prio = "high" if tbl.unsorted_pct >= 40.0 else "medium"
                actions.append(
                    MaintenanceAction(
                        schema_name=tbl.schema_name,
                        table_name=tbl.table_name,
                        action_type="VACUUM",
                        priority=prio,
                        reason=f"{tbl.unsorted_pct:.1f}% unsorted rows",
                        suggested_sql=f"VACUUM {fq};",
                    )
                )
            if tbl.stats_off_pct is not None and tbl.stats_off_pct >= 10.0:
                prio = "high" if tbl.stats_off_pct >= 25.0 else "medium"
                actions.append(
                    MaintenanceAction(
                        schema_name=tbl.schema_name,
                        table_name=tbl.table_name,
                        action_type="ANALYZE",
                        priority=prio,
                        reason=f"Statistics stale by {tbl.stats_off_pct:.1f}%",
                        suggested_sql=f"ANALYZE {fq};",
                    )
                )
            if tbl.skew_rows is not None and tbl.skew_rows >= 4.0:
                actions.append(
                    MaintenanceAction(
                        schema_name=tbl.schema_name,
                        table_name=tbl.table_name,
                        action_type="DISTKEY_REVIEW",
                        priority="high",
                        reason=f"Row skew {tbl.skew_rows:.2f}x across slices",
                        suggested_sql=f"-- Review DISTSTYLE/DISTKEY on {fq} via SVV_TABLE_INFO",
                    )
                )
                findings.append(
                    Finding(
                        rule_id="MAINTENANCE_SKEW_ACTION",
                        rule_name="Distribution Review Recommended",
                        category="table_health",
                        severity=Severity.HIGH,
                        title=f"Distribution key review needed on {fq}",
                        description=f"Observed {tbl.skew_rows:.2f}x slice row skew on {fq}.",
                        observed_value=tbl.skew_rows,
                        recommendation=f"Evaluate higher-cardinality DISTKEY for {fq}.",
                        affected_resource=fq,
                    )
                )

        order = {"high": 0, "medium": 1, "low": 2}
        actions.sort(key=lambda a: (order.get(a.priority, 9), a.schema_name, a.table_name))
        metrics = {
            "tables_evaluated": len(tables),
            "recommended_actions": len(actions),
            "high_priority_actions": sum(1 for a in actions if a.priority == "high"),
        }
        return MaintenancePlanResult(
            summary=f"Generated {len(actions)} read-only maintenance suggestion(s) "
            f"for {len(tables)} table(s).",
            metrics=metrics,
            findings=findings,
            recommendations=extract_recommendations(findings)
            or [a.suggested_sql for a in actions[:10]],
            health_score=compute_health_score(findings),
            actions=actions,
        )

    def collect(self, *, hours: int = 24, limit: int = 50) -> list[LoadErrorRecord]:
        return self.get_load_errors(hours=hours, limit=limit)
