"""Optional PostgreSQL HistoryStore backed by SQLAlchemy."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from redwatch.core.models import Finding, WorkloadSummary
from redwatch.exceptions import HistoryStoreError, OptionalDependencyError
from redwatch.history.base import HistoryStore
from redwatch.redaction import mask_secrets


class PostgresHistoryStore(HistoryStore):
    """PostgreSQL historical store (requires optional 'postgres' extra)."""

    def __init__(self, dsn: str) -> None:
        try:
            from sqlalchemy import create_engine, text
        except ImportError as exc:
            raise OptionalDependencyError(
                "PostgreSQL history storage requires SQLAlchemy and psycopg. "
                "Install with: pip install 'redwatch[postgres]'"
            ) from exc

        self._text = text
        try:
            self._engine = create_engine(dsn, pool_pre_ping=True)
            self._init_schema()
        except Exception as exc:  # noqa: BLE001
            raise HistoryStoreError(
                f"Failed initializing PostgreSQL history store: {mask_secrets(str(exc))}"
            ) from exc

    def _init_schema(self) -> None:
        stmts = (
            """
            CREATE TABLE IF NOT EXISTS redwatch_query_runs (
                id SERIAL PRIMARY KEY,
                query_id BIGINT NOT NULL,
                query_fingerprint TEXT NOT NULL DEFAULT '',
                execution_seconds DOUBLE PRECISION NOT NULL,
                queue_seconds DOUBLE PRECISION NOT NULL,
                recorded_at TIMESTAMPTZ NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS redwatch_table_sizes (
                id SERIAL PRIMARY KEY,
                table_fqn TEXT NOT NULL,
                size_mb DOUBLE PRECISION NOT NULL,
                row_count BIGINT NOT NULL,
                recorded_at TIMESTAMPTZ NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS redwatch_storage_totals (
                id SERIAL PRIMARY KEY,
                total_size_gb DOUBLE PRECISION NOT NULL,
                table_count INTEGER NOT NULL,
                recorded_at TIMESTAMPTZ NOT NULL
            )
            """,
        )
        with self._engine.begin() as conn:
            for stmt in stmts:
                conn.execute(self._text(stmt))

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
        with self._engine.begin() as conn:
            conn.execute(
                self._text(
                    "INSERT INTO redwatch_query_runs "
                    "(query_id, query_fingerprint, execution_seconds, queue_seconds, recorded_at) "
                    "VALUES (:qid, :fp, :exec_s, :q_s, :ts)"
                ),
                {
                    "qid": query_id,
                    "fp": query_fingerprint,
                    "exec_s": execution_seconds,
                    "q_s": queue_seconds,
                    "ts": ts,
                },
            )

    def get_query_observations(self, query_id: int, *, hours: int) -> list[tuple[datetime, float]]:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, hours))
        with self._engine.connect() as conn:
            rows = conn.execute(
                self._text(
                    "SELECT recorded_at, execution_seconds FROM redwatch_query_runs "
                    "WHERE query_id = :qid AND recorded_at >= :cutoff ORDER BY recorded_at ASC"
                ),
                {"qid": query_id, "cutoff": cutoff},
            ).fetchall()
        return [(r[0], float(r[1])) for r in rows]

    def get_fingerprint_observations(
        self, fingerprint: str, *, hours: int
    ) -> list[tuple[datetime, float]]:
        if not fingerprint:
            return []
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, hours))
        with self._engine.connect() as conn:
            rows = conn.execute(
                self._text(
                    "SELECT recorded_at, execution_seconds FROM redwatch_query_runs "
                    "WHERE query_fingerprint = :fp AND recorded_at >= :cutoff "
                    "ORDER BY recorded_at ASC"
                ),
                {"fp": fingerprint, "cutoff": cutoff},
            ).fetchall()
        return [(r[0], float(r[1])) for r in rows]

    def record_table_size(
        self,
        *,
        table_fqn: str,
        size_mb: float,
        row_count: int,
        recorded_at: datetime | None = None,
    ) -> None:
        ts = recorded_at or datetime.now(timezone.utc)
        with self._engine.begin() as conn:
            conn.execute(
                self._text(
                    "INSERT INTO redwatch_table_sizes "
                    "(table_fqn, size_mb, row_count, recorded_at) "
                    "VALUES (:fqn, :sz, :rc, :ts)"
                ),
                {"fqn": table_fqn, "sz": size_mb, "rc": row_count, "ts": ts},
            )

    def get_table_size_history(self, table_fqn: str, *, hours: int = 168) -> list[dict[str, Any]]:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, hours))
        with self._engine.connect() as conn:
            rows = conn.execute(
                self._text(
                    "SELECT recorded_at, size_mb, row_count FROM redwatch_table_sizes "
                    "WHERE table_fqn = :fqn AND recorded_at >= :cutoff ORDER BY recorded_at ASC"
                ),
                {"fqn": table_fqn, "cutoff": cutoff},
            ).fetchall()
        return [
            {"recorded_at": r[0].isoformat(), "size_mb": float(r[1]), "row_count": int(r[2])}
            for r in rows
        ]

    def record_storage_total(
        self,
        *,
        total_size_gb: float,
        table_count: int,
        recorded_at: datetime | None = None,
    ) -> None:
        ts = recorded_at or datetime.now(timezone.utc)
        with self._engine.begin() as conn:
            conn.execute(
                self._text(
                    "INSERT INTO redwatch_storage_totals (total_size_gb, table_count, recorded_at) "
                    "VALUES (:gb, :cnt, :ts)"
                ),
                {"gb": total_size_gb, "cnt": table_count, "ts": ts},
            )

    def get_storage_trends(self, *, hours: int = 168) -> list[dict[str, Any]]:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=max(1, hours))
        with self._engine.connect() as conn:
            rows = conn.execute(
                self._text(
                    "SELECT recorded_at, total_size_gb, table_count FROM redwatch_storage_totals "
                    "WHERE recorded_at >= :cutoff ORDER BY recorded_at ASC"
                ),
                {"cutoff": cutoff},
            ).fetchall()
        return [
            {
                "recorded_at": r[0].isoformat(),
                "total_size_gb": float(r[1]),
                "table_count": int(r[2]),
            }
            for r in rows
        ]

    def record_workload(self, summary: WorkloadSummary) -> None:
        return None

    def record_findings(self, findings: list[Finding]) -> None:
        return None

    def close(self) -> None:
        self._engine.dispose()
