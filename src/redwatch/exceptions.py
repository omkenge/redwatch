"""Typed exception hierarchy for the Redwatch Python SDK."""

from __future__ import annotations

from typing import Any


class RedwatchError(Exception):
    """Base exception for all Redwatch SDK errors."""

    def __init__(
        self,
        message: str,
        *,
        error_code: str = "REDWATCH_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.details = details or {}


class ConfigurationError(RedwatchError):
    """Raised when connection settings, history DSNs, or rule configs are invalid."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="CONFIGURATION_ERROR", details=details)


class ConnectionError(RedwatchError):
    """Raised when connecting to Redshift or AWS APIs fails."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="CONNECTION_ERROR", details=details)


class AuthenticationError(ConnectionError):
    """Raised when IAM, Secrets Manager, or database authentication fails."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, details=details)
        self.error_code = "AUTHENTICATION_ERROR"


class PermissionError(RedwatchError):
    """Raised when IAM actions or Redshift system-view SELECT permissions are missing."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="INSUFFICIENT_PERMISSIONS", details=details)


class QueryExecutionError(RedwatchError):
    """Raised when a Redshift query fails or is aborted."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="QUERY_EXECUTION_ERROR", details=details)


class QueryTimeoutError(QueryExecutionError):
    """Raised when a Redshift query exceeds the configured timeout."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, details=details)
        self.error_code = "QUERY_TIMEOUT"


class ThrottlingError(RedwatchError):
    """Raised when AWS APIs throttle requests beyond retry limits."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="THROTTLING_ERROR", details=details)


class UnsupportedCapabilityError(RedwatchError):
    """Raised when an operation or system view is unsupported on the target deployment."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="UNSUPPORTED_CAPABILITY", details=details)


class ReadOnlyViolationError(RedwatchError):
    """Raised when non-read-only SQL is blocked by Redwatch safety guardrails."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="READ_ONLY_VIOLATION", details=details)


class HistoryStoreError(RedwatchError):
    """Raised when historical persistence operations fail."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="HISTORY_STORE_ERROR", details=details)


class OptionalDependencyError(RedwatchError):
    """Raised when an optional extra (e.g. pandas, pyarrow, psycopg) is required."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message, error_code="OPTIONAL_DEPENDENCY_MISSING", details=details)
