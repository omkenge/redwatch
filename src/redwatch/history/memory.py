"""Thread-safe in-memory HistoryStore implementation."""

from __future__ import annotations

import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from redwatch.core.models import Finding, WorkloadSummary
from redwatch.history.base import HistoryStore


class InMemoryHistoryStore(HistoryStore):
    """Ephemeral in-memory store for unit tests and single-process comparisons."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._queries: dict[int, list[tuple[datetime, float]]] = defaultdict(list)
        self._fingerprints: dict[str, list[tuple[datetime, float]]] = defaultdict(list)
        self._tables: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self._storage: list[dict[str, Any]] = []
        self._workloads: list[WorkloadSummary] = []
        self._findings: list[Finding] = []

    def record_query_run(
        self,
        *,
        query_id: int,
        execution_seconds: float,
        queue_seconds: float,
        recorded_at: datetime | None = None,
        query_fingerprint: str = "",
    ) -> None:
        ts = recorded_at or datetime.now(timezone.utc)
        with self._lock:
            self._queries[query_id].append((ts, execution_seconds))
            if query_fingerprint:
                self._fingerprints[query_fingerprint].append((ts, execution_seconds))

    def get_query_observations(self, query_id: int, *, hours: int) -> list[tuple[datetime, float]]:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, hours))
        with self._lock:
            return [(ts, val) for ts, val in self._queries.get(query_id, []) if ts >= cutoff]

    def get_fingerprint_observations(
        self, fingerprint: str, *, hours: int
    ) -> list[tuple[datetime, float]]:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, hours))
        with self._lock:
            return [
                (ts, val) for ts, val in self._fingerprints.get(fingerprint, []) if ts >= cutoff
            ]

    def record_table_size(
        self,
        *,
        table_fqn: str,
        size_mb: float,
        row_count: int,
        recorded_at: datetime | None = None,
    ) -> None:
        ts = recorded_at or datetime.now(timezone.utc)
        with self._lock:
            self._tables[table_fqn].append(
                {
                    "recorded_at": ts.isoformat(),
                    "size_mb": size_mb,
                    "row_count": row_count,
                    "_ts": ts,
                }
            )

    def get_table_size_history(self, table_fqn: str, *, hours: int = 168) -> list[dict[str, Any]]:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, hours))
        with self._lock:
            return [
                {k: v for k, v in item.items() if k != "_ts"}
                for item in self._tables.get(table_fqn, [])
                if item["_ts"] >= cutoff
            ]

    def record_storage_total(
        self,
        *,
        total_size_gb: float,
        table_count: int,
        recorded_at: datetime | None = None,
    ) -> None:
        ts = recorded_at or datetime.now(timezone.utc)
        with self._lock:
            self._storage.append(
                {
                    "recorded_at": ts.isoformat(),
                    "total_size_gb": total_size_gb,
                    "table_count": table_count,
                    "_ts": ts,
                }
            )

    def get_storage_trends(self, *, hours: int = 168) -> list[dict[str, Any]]:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, hours))
        with self._lock:
            return [
                {k: v for k, v in item.items() if k != "_ts"}
                for item in self._storage
                if item["_ts"] >= cutoff
            ]

    def record_workload(self, summary: WorkloadSummary) -> None:
        with self._lock:
            self._workloads.append(summary)

    def record_findings(self, findings: list[Finding]) -> None:
        with self._lock:
            self._findings.extend(findings)

    def close(self) -> None:
        return None
