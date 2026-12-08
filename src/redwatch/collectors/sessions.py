"""Sessions, transaction locks, blocking chains, and user workload collectors."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from redwatch.config import DeploymentType, RedwatchConfig
from redwatch.core.base import BaseCollector
from redwatch.core.connection import RedshiftConnection
from redwatch.core.models import (
    BlockingChain,
    Finding,
    LockRecord,
    SessionRecord,
    Severity,
    UserWorkloadStat,
)
from redwatch.core.results import BlockingAnalysisResult
from redwatch.exceptions import UnsupportedCapabilityError
from redwatch.intelligence import compute_health_score, extract_recommendations
from redwatch.sql import (
    build_active_sessions_sql,
    build_locks_sql,
    build_user_workload_sql,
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


class SessionCollector(BaseCollector):
    """Collects active Redshift sessions, locks, blocking chains, and per-user rollups."""

    name = "sessions"

    def __init__(self, connection: RedshiftConnection, config: RedwatchConfig) -> None:
        self._conn = connection
        self._config = config

    def get_active_sessions(self, *, limit: int = 100) -> list[SessionRecord]:
        """Return currently active or recent sessions."""
        sql = build_active_sessions_sql(
            deployment_type=self._config.deployment_type, limit=limit
        )
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-active-sessions")
        src = (
            "stv_sessions"
            if self._config.deployment_type == DeploymentType.PROVISIONED
            else "sys_session_history"
        )
        return [
            SessionRecord(
                session_id=int(r["session_id"]) if r.get("session_id") is not None else None,
                process_id=int(r["process_id"]) if r.get("process_id") is not None else None,
                user_id=int(r["user_id"]) if r.get("user_id") is not None else None,
                user_name=str(r.get("user_name") or ""),
                database_name=str(r.get("database_name") or ""),
                status=str(r.get("status") or "active"),
                start_time=_parse_ts(r.get("start_time")),
                remotehost=str(r["remotehost"]) if r.get("remotehost") is not None else None,
                source=src,
            )
            for r in rows
        ]

    def get_locks(self, *, blocking_only: bool = False, limit: int = 100) -> list[LockRecord]:
        """Return active and waiting relation locks from SVV_TRANSACTIONS (Provisioned)."""
        if self._config.deployment_type == DeploymentType.SERVERLESS:
            raise UnsupportedCapabilityError(
                "Relation-level lock tree inspection via SVV_TRANSACTIONS is only supported "
                "on Redshift Provisioned clusters."
            )
        sql = build_locks_sql(blocking_only=blocking_only, limit=limit)
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-locks")
        return [
            LockRecord(
                pid=int(r["pid"]),
                transaction_id=(
                    int(r["transaction_id"]) if r.get("transaction_id") is not None else None
                ),
                relation_id=(
                    int(r["relation_id"]) if r.get("relation_id") is not None else None
                ),
                schema_name=str(r.get("schema_name") or ""),
                table_name=str(r.get("table_name") or ""),
                lock_mode=str(r.get("lock_mode") or ""),
                granted=bool(r.get("granted", True)),
                lock_status="granted" if r.get("granted", True) else "waiting",
                user_name=str(r.get("user_name") or ""),
            )
            for r in rows
        ]

    def detect_blocking_chains(self, *, limit: int = 200) -> BlockingAnalysisResult:
        """Correlate waiting lock requests with lock holders on the same relation."""
        locks = self.get_locks(blocking_only=False, limit=limit)
        holders_by_rel: dict[int, list[LockRecord]] = {}
        waiters: list[LockRecord] = []
        for lock in locks:
            if lock.granted and lock.relation_id is not None:
                holders_by_rel.setdefault(lock.relation_id, []).append(lock)
            elif not lock.granted:
                waiters.append(lock)

        chains: list[BlockingChain] = []
        findings: list[Finding] = []
        for w in waiters:
            holders = holders_by_rel.get(w.relation_id or -1, [])
            for h in holders:
                if h.pid == w.pid:
                    continue
                fq = f"{w.schema_name}.{w.table_name}".strip(".") or str(w.relation_id or "unknown")
                chain = BlockingChain(
                    waiter_pid=w.pid,
                    blocker_pid=h.pid,
                    waiter_user=w.user_name,
                    blocker_user=h.user_name,
                    table_name=fq,
                    lock_mode=w.lock_mode or h.lock_mode,
                    summary=(
                        f"PID {w.pid} ({w.user_name or 'unknown'}) waiting on {w.lock_mode} "
                        f"for {fq}, held by PID {h.pid} ({h.user_name or 'unknown'})."
                    ),
                )
                chains.append(chain)
                findings.append(
                    Finding(
                        rule_id="BLOCKING_LOCK",
                        rule_name="Blocking Transaction Lock",
                        category="workload",
                        severity=Severity.HIGH,
                        title=f"Lock contention on {fq} (waiter PID {w.pid}, blocker PID {h.pid})",
                        description=chain.summary,
                        observed_value=w.pid,
                        evidence={
                            "waiter_pid": w.pid,
                            "blocker_pid": h.pid,
                            "lock_mode": chain.lock_mode,
                            "table": fq,
                        },
                        confidence=0.95,
                        recommendation=(
                            f"Inspect long-running transaction on PID {h.pid} "
                            f"(table {fq}); coordinate commit/rollback with owner if safe."
                        ),
                        affected_resource=fq,
                    )
                )

        metrics = {
            "total_locks": len(locks),
            "waiting_locks": len(waiters),
            "blocking_chains": len(chains),
        }
        summary = (
            f"Detected {len(chains)} blocking chain(s) across {len(locks)} lock(s)."
            if chains
            else f"No blocking lock chains detected ({len(locks)} active lock(s))."
        )
        return BlockingAnalysisResult(
            summary=summary,
            metrics=metrics,
            findings=findings,
            recommendations=extract_recommendations(findings),
            health_score=compute_health_score(findings),
            locks=locks,
            chains=chains,
        )

    def get_user_workload_breakdown(
        self, *, hours: int = 24, limit: int = 50
    ) -> list[UserWorkloadStat]:
        """Aggregate query count, duration, scanned MB, and spill MB per user & database."""
        sql = build_user_workload_sql(hours=hours, limit=limit)
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-user-workload")
        return [
            UserWorkloadStat(
                user_id=int(r["user_id"]) if r.get("user_id") is not None else None,
                database_name=str(r.get("database_name") or ""),
                query_count=int(r.get("query_count") or 0),
                failed_count=int(r.get("failed_count") or 0),
                avg_execution_seconds=float(r.get("avg_execution_seconds") or 0.0),
                max_execution_seconds=float(r.get("max_execution_seconds") or 0.0),
                total_scanned_mb=float(r.get("total_scanned_mb") or 0.0),
                total_spill_mb=float(r.get("total_spill_mb") or 0.0),
            )
            for r in rows
        ]

    def collect(self, *, limit: int = 100) -> list[SessionRecord]:
        return self.get_active_sessions(limit=limit)
