"""Abstract interfaces for Redshift connections, collectors, and history stores."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class QueryExecutor(ABC):
    """Interface for executing read-only SQL queries against Amazon Redshift."""

    @abstractmethod
    def execute_read_only(
        self,
        sql: str,
        *,
        statement_name: str | None = None,
        timeout_seconds: float | None = None,
    ) -> list[dict[str, Any]]:
        """Validate and execute a read-only SQL statement, returning row dicts."""

    @abstractmethod
    def test_connection(self) -> bool:
        """Verify live connectivity to Redshift."""

    @abstractmethod
    def close(self) -> None:
        """Release underlying connection or client resources."""


class BaseCollector(ABC):
    """Base interface for Redwatch observability collectors."""

    name: str

    @abstractmethod
    def collect(self, *args: Any, **kwargs: Any) -> Any:
        """Collect structured telemetry for this Redshift observability domain."""
