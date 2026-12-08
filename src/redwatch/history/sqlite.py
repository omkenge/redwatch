"""Zero-dependency SQLite HistoryStore using Python's standard sqlite3 module."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from redwatch.core.models import Finding, WorkloadSummary
from redwatch.exceptions import HistoryStoreError
from redwatch.history.base import HistoryStore


class SQLiteHistoryStore(HistoryStore):
    """Persistent local SQLite store for historical Redshift snapshots and findings."""

    def __init__(self, db_path: str | Path) -> None:
        self._path = str(db_path)
        if self._path != ":memory:":
            Path(self._path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        try:
            self._conn = sqlite3.connect(self._path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._init_schema()
        except sqlite3.Error as exc:
            raise HistoryStoreError(f"Failed opening SQLite history store: {exc}") from exc

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS query_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    query_id INTEGER NOT NULL,
                    query_fingerprint TEXT NOT NULL DEFAULT '',
                    execution_seconds REAL NOT NULL,
                    queue_seconds REAL NOT NULL,
                    recorded_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_query_runs_qid ON query_runs(query_id, recorded_at);

                CREATE TABLE IF NOT EXISTS table_sizes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    table_fqn TEXT NOT NULL,
                    size_mb REAL NOT NULL,
                    row_count INTEGER NOT NULL,
                    recorded_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_table_sizes_fqn
                    ON table_sizes(table_fqn, recorded_at);

                CREATE TABLE IF NOT EXISTS storage_totals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    total_size_gb REAL NOT NULL,
                    table_count INTEGER NOT NULL,
                    recorded_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS workload_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    total_queries INTEGER NOT NULL,
                    failed_queries INTEGER NOT NULL,
                    avg_queue_seconds REAL NOT NULL,
                    recorded_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS findings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    rule_id TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    affected_resource TEXT NOT NULL,
                    title TEXT NOT NULL,
                    detected_at TEXT NOT NULL
                );
                """
            )
            cols = {
                r["name"]
                for r in self._conn.execute("PRAGMA table_info(query_runs)").fetchall()
            }
            if "query_fingerprint" not in cols:
                self._conn.execute(
                    "ALTER TABLE query_runs ADD COLUMN query_fingerprint TEXT NOT NULL DEFAULT ''"
                )
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_query_runs_fp "
                "ON query_runs(query_fingerprint, recorded_at)"
            )

    def record_query_run(
        self,
        *,
        query_id: int,
        execution_seconds: float,
        queue_seconds: float,
        recorded_at: datetime | None = None,
        query_fingerprint: str = "",
    ) -> None:
        ts = (recorded_at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO query_runs "
                "(query_id, query_fingerprint, execution_seconds, queue_seconds, recorded_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (query_id, query_fingerprint, execution_seconds, queue_seconds, ts),
            )

    def get_query_observations(self, query_id: int, *, hours: int) -> list[tuple[datetime, float]]:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=max(1, hours))).isoformat()
        with self._lock:
            rows = self._conn.execute(
                "SELECT recorded_at, execution_seconds FROM query_runs "
                "WHERE query_id = ? AND recorded_at >= ? ORDER BY recorded_at ASC",
                (query_id, cutoff),
            ).fetchall()
        return [
            (datetime.fromisoformat(r["recorded_at"]), float(r["execution_seconds"]))
            for r in rows
        ]

    def get_fingerprint_observations(
        self, fingerprint: str, *, hours: int
    ) -> list[tuple[datetime, float]]:
        if not fingerprint:
            return []
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=max(1, hours))).isoformat()
        with self._lock:
            rows = self._conn.execute(
                "SELECT recorded_at, execution_seconds FROM query_runs "
                "WHERE query_fingerprint = ? AND recorded_at >= ? ORDER BY recorded_at ASC",
                (fingerprint, cutoff),
            ).fetchall()
        return [
            (datetime.fromisoformat(r["recorded_at"]), float(r["execution_seconds"]))
            for r in rows
        ]

    def record_table_size(
        self,
        *,
        table_fqn: str,
        size_mb: float,
        row_count: int,
        recorded_at: datetime | None = None,
    ) -> None:
        ts = (recorded_at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO table_sizes (table_fqn, size_mb, row_count, recorded_at) "
                "VALUES (?, ?, ?, ?)",
                (table_fqn, size_mb, row_count, ts),
            )

    def get_table_size_history(self, table_fqn: str, *, hours: int = 168) -> list[dict[str, Any]]:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=max(1, hours))).isoformat()
        with self._lock:
            rows = self._conn.execute(
                "SELECT recorded_at, size_mb, row_count FROM table_sizes "
                "WHERE table_fqn = ? AND recorded_at >= ? ORDER BY recorded_at ASC",
                (table_fqn, cutoff),
            ).fetchall()
        return [dict(r) for r in rows]

    def record_storage_total(
        self,
        *,
        total_size_gb: float,
        table_count: int,
        recorded_at: datetime | None = None,
    ) -> None:
        ts = (recorded_at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO storage_totals (total_size_gb, table_count, recorded_at) "
                "VALUES (?, ?, ?)",
                (total_size_gb, table_count, ts),
            )

    def get_storage_trends(self, *, hours: int = 168) -> list[dict[str, Any]]:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=max(1, hours))).isoformat()
        with self._lock:
            rows = self._conn.execute(
                "SELECT recorded_at, total_size_gb, table_count FROM storage_totals "
                "WHERE recorded_at >= ? ORDER BY recorded_at ASC",
                (cutoff,),
            ).fetchall()
        return [dict(r) for r in rows]

    def record_workload(self, summary: WorkloadSummary) -> None:
        ts = summary.collected_at.astimezone(timezone.utc).isoformat()
        with self._lock, self._conn:
            self._conn.execute(
                "INSERT INTO workload_history "
                "(total_queries, failed_queries, avg_queue_seconds, recorded_at) "
                "VALUES (?, ?, ?, ?)",
                (summary.total_queries, summary.failed_queries, summary.avg_queue_seconds, ts),
            )

    def record_findings(self, findings: list[Finding]) -> None:
        if not findings:
            return
        with self._lock, self._conn:
            self._conn.executemany(
                "INSERT INTO findings (rule_id, severity, affected_resource, title, detected_at) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    (
                        f.rule_id,
                        f.severity.value,
                        f.affected_resource,
                        f.title,
                        f.detected_at.astimezone(timezone.utc).isoformat(),
                    )
                    for f in findings
                ],
            )

    def close(self) -> None:
        with self._lock:
            self._conn.close()
