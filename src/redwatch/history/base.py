"""HistoryStore interface and DSN factory for optional historical observability."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from redwatch.core.models import Finding, WorkloadSummary
from redwatch.exceptions import ConfigurationError

_WINDOW_RE = re.compile(r"^(\d+)\s*([hd])$", re.IGNORECASE)


def parse_window_hours(window: str) -> int:
    """Parse window strings like '24h' or '7d' into integer hours."""
    match = _WINDOW_RE.match(window.strip())
    if not match:
        raise ConfigurationError(
            f"Invalid time window '{window}'. Expected format like '24h' or '7d'."
        )
    qty = int(match.group(1))
    unit = match.group(2).lower()
    return qty * 24 if unit == "d" else qty


class HistoryStore(ABC):
    """Persistence contract for historical Redshift metrics, table sizes, and findings."""

    @abstractmethod
    def record_query_run(
        self,
        *,
        query_id: int,
        execution_seconds: float,
        queue_seconds: float,
        recorded_at: datetime | None = None,
        query_fingerprint: str = "",
    ) -> None:
        """Persist a query execution duration observation."""

    @abstractmethod
    def get_query_observations(
        self,
        query_id: int,
        *,
        hours: int,
    ) -> list[tuple[datetime, float]]:
        """Return (timestamp, execution_seconds) observations within the last N hours."""

    def get_query_baseline(self, query_id: int, *, hours: int = 168) -> float | None:
        """Return mean execution duration for query_id across stored history, or None."""
        obs = self.get_query_observations(query_id, hours=hours)
        if not obs:
            return None
        return sum(val for _, val in obs) / len(obs)

    def get_fingerprint_observations(
        self,
        fingerprint: str,
        *,
        hours: int,
    ) -> list[tuple[datetime, float]]:
        """Return (timestamp, execution_seconds) observations for a normalized SQL fingerprint."""
        return []

    def get_fingerprint_baseline(self, fingerprint: str, *, hours: int = 168) -> float | None:
        """Return mean execution duration for a SQL template fingerprint, or None."""
        obs = self.get_fingerprint_observations(fingerprint, hours=hours)
        if not obs:
            return None
        return sum(val for _, val in obs) / len(obs)

    @abstractmethod
    def record_table_size(
        self,
        *,
        table_fqn: str,
        size_mb: float,
        row_count: int,
        recorded_at: datetime | None = None,
    ) -> None:
        """Persist a table storage snapshot."""

    @abstractmethod
    def get_table_size_history(
        self,
        table_fqn: str,
        *,
        hours: int = 168,
    ) -> list[dict[str, Any]]:
        """Return chronological table storage snapshots within the last N hours."""

    def get_previous_table_size(
        self, table_fqn: str, *, current_size_mb: float | None = None
    ) -> float | None:
        """Return the most recent prior stored size_mb for table_fqn if available."""
        hist = self.get_table_size_history(table_fqn, hours=24 * 30)
        if not hist:
            return None
        latest = float(hist[-1]["size_mb"])
        if current_size_mb is not None and len(hist) >= 2 and abs(latest - current_size_mb) < 1e-6:
            return float(hist[-2]["size_mb"])
        return latest

    @abstractmethod
    def record_storage_total(
        self,
        *,
        total_size_gb: float,
        table_count: int,
        recorded_at: datetime | None = None,
    ) -> None:
        """Persist total database storage snapshot."""

    @abstractmethod
    def get_storage_trends(self, *, hours: int = 168) -> list[dict[str, Any]]:
        """Return chronological total storage snapshots."""

    @abstractmethod
    def record_workload(self, summary: WorkloadSummary) -> None:
        """Persist a workload summary snapshot."""

    @abstractmethod
    def record_findings(self, findings: list[Finding]) -> None:
        """Persist diagnostic findings."""

    @abstractmethod
    def close(self) -> None:
        """Close underlying storage handles."""


def create_history_store(dsn: str | None) -> HistoryStore | None:
    """Instantiate an InMemory, SQLite, or PostgreSQL HistoryStore from a DSN."""
    if not dsn:
        return None
    cleaned = dsn.strip()
    if cleaned in {"memory://", ":memory:"}:
        from redwatch.history.memory import InMemoryHistoryStore

        return InMemoryHistoryStore()
    if cleaned.startswith("sqlite:///"):
        from redwatch.history.sqlite import SQLiteHistoryStore

        return SQLiteHistoryStore(cleaned.removeprefix("sqlite:///"))
    if cleaned.startswith(("postgresql://", "postgres://", "postgresql+")):
        from redwatch.history.postgres import PostgresHistoryStore

        return PostgresHistoryStore(cleaned)
    raise ConfigurationError(
        f"Unsupported history_store DSN '{dsn}'. Use 'memory://', 'sqlite:///path.db', "
        "or 'postgresql://...'."
    )
