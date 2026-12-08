"""Query observability collector extracting SYS_QUERY_HISTORY and step details."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from redwatch.config import DeploymentType, RedwatchConfig
from redwatch.core.base import BaseCollector
from redwatch.core.connection import RedshiftConnection
from redwatch.core.models import QueryDetailStep, QueryExecutionStats, QueryRecord
from redwatch.exceptions import PermissionError, QueryExecutionError
from redwatch.redaction import mask_secrets, redact_sql
from redwatch.sql import (
    build_expensive_queries_sql,
    build_inflight_provisioned_sql,
    build_query_detail_sql,
    build_running_queries_sql,
    build_svl_query_summary_sql,
    build_sys_query_history_sql,
    build_sys_query_text_sql,
    fingerprint_sql,
)


def _parse_ts(raw: Any) -> datetime | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return (
            raw.replace(tzinfo=timezone.utc)
            if raw.tzinfo is None
            else raw.astimezone(timezone.utc)
        )
    if isinstance(raw, str):
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return (
                dt.replace(tzinfo=timezone.utc)
                if dt.tzinfo is None
                else dt.astimezone(timezone.utc)
            )
        except ValueError:
            return None
    return None


class QueryCollector(BaseCollector):
    """Collects query history, running/failed/slow queries, and execution details."""

    name = "queries"

    def __init__(self, connection: RedshiftConnection, config: RedwatchConfig) -> None:
        self._conn = connection
        self._config = config

    def _to_query_record(
        self, row: dict[str, Any], *, source: str = "sys_query_history"
    ) -> QueryRecord:
        spill_mb = float(row.get("spill_mb") or 0.0)
        scanned_raw = row.get("scanned_bytes")
        raw_text = str(row.get("query_text") or "")
        return QueryRecord(
            query_id=int(row.get("query_id") or 0),
            query_text=redact_sql(
                raw_text,
                redact_literals=self._config.redact_sql_literals,
            ),
            query_fingerprint=fingerprint_sql(raw_text),
            query_type=str(row.get("query_type") or "UNKNOWN"),
            user_id=int(row["user_id"]) if row.get("user_id") is not None else None,
            database_name=str(row.get("database_name") or self._config.database),
            session_id=int(row["session_id"]) if row.get("session_id") is not None else None,
            transaction_id=(
                int(row["transaction_id"]) if row.get("transaction_id") is not None else None
            ),
            status=str(row.get("status") or "unknown").lower(),
            start_time=_parse_ts(row.get("start_time")),
            end_time=_parse_ts(row.get("end_time")),
            execution_seconds=round(float(row.get("execution_seconds") or 0.0), 4),
            queue_seconds=round(float(row.get("queue_seconds") or 0.0), 4),
            planning_seconds=(
                round(float(row["planning_seconds"]), 4)
                if row.get("planning_seconds") is not None
                else None
            ),
            elapsed_seconds=round(float(row.get("elapsed_seconds") or 0.0), 4),
            returned_rows=int(row.get("returned_rows") or 0),
            returned_bytes=int(row.get("returned_bytes") or 0),
            scanned_bytes=int(scanned_raw) if scanned_raw is not None else None,
            is_disk_based=bool(int(row.get("is_disk_based") or 0)) or spill_mb > 0,
            spill_mb=round(spill_mb, 4),
            error_message=(
                mask_secrets(str(row["error_message"])) if row.get("error_message") else None
            ),
            source_view=source,
        )

    def get_query_history(
        self,
        *,
        hours: int = 24,
        limit: int = 200,
        user_id: int | None = None,
        database: str | None = None,
        query_type: str | None = None,
        status: str | None = None,
        min_duration_seconds: float | None = None,
    ) -> list[QueryRecord]:
        """Retrieve time-bounded query execution history with optional filters."""
        sql = build_sys_query_history_sql(
            hours=hours,
            limit=limit,
            min_duration_seconds=min_duration_seconds,
            user_id=user_id,
            database=database,
            query_type=query_type,
            status=status,
        )
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-query-history")
        return [self._to_query_record(row) for row in rows]

    def get_slow_queries(
        self,
        *,
        hours: int = 24,
        threshold_seconds: float = 60.0,
        limit: int = 50,
    ) -> list[QueryRecord]:
        """Retrieve completed/finished queries exceeding threshold_seconds."""
        return self.get_query_history(
            hours=hours,
            limit=limit,
            min_duration_seconds=threshold_seconds,
        )

    def get_failed_queries(self, *, hours: int = 24, limit: int = 50) -> list[QueryRecord]:
        """Retrieve failed or cancelled queries within the time window."""
        sql = build_sys_query_history_sql(
            hours=hours,
            limit=limit,
            statuses=("failed", "canceled", "cancelled"),
        )
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-failed-queries")
        return [self._to_query_record(row) for row in rows]

    def get_running_queries(self, *, limit: int = 100) -> list[QueryRecord]:
        """Retrieve currently inflight/queued queries."""
        sql = build_running_queries_sql(limit=limit)
        try:
            rows = self._conn.execute_read_only(sql, statement_name="redwatch-running-queries")
            return [self._to_query_record(row) for row in rows]
        except (PermissionError, QueryExecutionError):
            if self._config.deployment_type != DeploymentType.PROVISIONED:
                raise
            fallback = build_inflight_provisioned_sql(limit=limit)
            rows = self._conn.execute_read_only(fallback, statement_name="redwatch-inflight")
            return [
                self._to_query_record({**row, "status": "running"}, source="stv_inflight")
                for row in rows
            ]

    def get_expensive_queries(self, *, hours: int = 24, limit: int = 20) -> list[QueryRecord]:
        """Rank top resource-consuming queries by scan bytes, disk spill, and duration."""
        sql = build_expensive_queries_sql(hours=hours, limit=limit)
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-expensive-queries")
        return [self._to_query_record(row) for row in rows]

    def get_query_record(self, query_id: int) -> QueryRecord | None:
        """Fetch a single query record by query_id (including full text if available)."""
        sql = build_sys_query_history_sql(hours=24 * 7, limit=1, query_id=query_id)
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-query-lookup")
        if not rows:
            return None
        rec = self._to_query_record(rows[0])
        try:
            txt_rows = self._conn.execute_read_only(
                build_sys_query_text_sql(query_id=query_id),
                statement_name="redwatch-query-text",
            )
            if txt_rows:
                full_sql = "".join(str(r.get("text") or "") for r in txt_rows)
                rec = rec.model_copy(
                    update={
                        "query_text": redact_sql(
                            full_sql, redact_literals=self._config.redact_sql_literals
                        )
                    }
                )
        except (PermissionError, QueryExecutionError):
            pass
        return rec

    def get_query_details(self, *, query_id: int) -> list[QueryDetailStep]:
        """Extract step-level execution metrics from SYS_QUERY_DETAIL (or SVL fallback)."""
        try:
            rows = self._conn.execute_read_only(
                build_query_detail_sql(query_id=query_id),
                statement_name="redwatch-query-detail",
            )
        except (PermissionError, QueryExecutionError):
            if self._config.deployment_type != DeploymentType.PROVISIONED:
                raise
            rows = self._conn.execute_read_only(
                build_svl_query_summary_sql(query_id=query_id),
                statement_name="redwatch-svl-summary",
            )

        steps: list[QueryDetailStep] = []
        for row in rows:
            steps.append(
                QueryDetailStep(
                    query_id=int(row.get("query_id") or query_id),
                    step_name=str(row.get("step_name") or ""),
                    segment_id=(
                        int(row["segment_id"]) if row.get("segment_id") is not None else None
                    ),
                    step_id=int(row["step_id"]) if row.get("step_id") is not None else None,
                    duration_seconds=round(float(row.get("duration_seconds") or 0.0), 4),
                    input_bytes=int(row.get("input_bytes") or 0),
                    output_bytes=int(row.get("output_bytes") or 0),
                    input_rows=int(row.get("input_rows") or 0),
                    output_rows=int(row.get("output_rows") or 0),
                    blocks_read=int(row.get("blocks_read") or 0),
                    blocks_write=int(row.get("blocks_write") or 0),
                    spilled_local_blocks=int(row.get("spilled_local_blocks") or 0),
                    spilled_remote_blocks=int(row.get("spilled_remote_blocks") or 0),
                    is_disk_based=bool(int(row.get("is_disk_based") or 0)),
                    workmem_bytes=(
                        int(row["workmem_bytes"]) if row.get("workmem_bytes") is not None else None
                    ),
                )
            )
        return steps

    def get_query_execution_stats(
        self,
        *,
        query_id: int,
        include_explain: bool = False,
    ) -> QueryExecutionStats:
        """Aggregate step-level metrics and optionally collect EXPLAIN plan."""
        steps = self.get_query_details(query_id=query_id)
        total_in = sum(s.input_bytes for s in steps) / (1024.0 * 1024.0)
        total_out = sum(s.output_bytes for s in steps) / (1024.0 * 1024.0)
        total_spill = sum(s.spilled_local_blocks + s.spilled_remote_blocks for s in steps)
        has_spill = any(s.is_disk_based for s in steps) or total_spill > 0
        max_step = max((s.duration_seconds for s in steps), default=0.0)

        explain_lines: list[str] = []
        if include_explain:
            rec = self.get_query_record(query_id)
            if rec and rec.query_text and "[REDACTED]" not in rec.query_text:
                try:
                    explain_rows = self._conn.execute_read_only(
                        f"EXPLAIN {rec.query_text}",
                        statement_name="redwatch-explain",
                        allow_explain=True,
                    )
                    explain_lines = [
                        str(next(iter(r.values()))) for r in explain_rows if r
                    ]
                except Exception:  # noqa: BLE001
                    explain_lines = []

        return QueryExecutionStats(
            query_id=query_id,
            total_steps=len(steps),
            total_input_mb=round(total_in, 4),
            total_output_mb=round(total_out, 4),
            total_spill_mb=round(float(total_spill), 4),
            total_blocks_read=sum(s.blocks_read for s in steps),
            total_blocks_write=sum(s.blocks_write for s in steps),
            max_step_duration_seconds=round(max_step, 4),
            has_disk_spill=has_spill,
            steps=steps,
            explain_plan=explain_lines,
        )

    def collect(self, *, hours: int = 24, limit: int = 200) -> list[QueryRecord]:
        return self.get_query_history(hours=hours, limit=limit)
