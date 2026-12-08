"""Exceptions raised by the RedWatch SDK."""

from __future__ import annotations


class RedWatchError(Exception):
    """Base exception for all RedWatch SDK errors."""

    def __init__(self, message: str, *, error_code: str = "REDWATCH_ERROR") -> None:
        super().__init__(message)
        self.error_code = error_code


class ConfigurationError(RedWatchError):
    """Raised when target settings or KPI definitions are invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="CONFIG_ERROR")


class ConnectorError(RedWatchError):
    """Raised when Redshift Data API execution or polling fails."""

    def __init__(self, message: str, *, error_code: str = "CONNECTOR_ERROR") -> None:
        super().__init__(message, error_code=error_code)


class InsufficientPermissionsError(ConnectorError):
    """Raised when AWS IAM or Redshift SQL permissions are missing."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="INSUFFICIENT_PERMISSIONS")


class ThrottlingError(ConnectorError):
    """Raised when Redshift Data API throttles requests."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="THROTTLED")


class StatementTimeoutError(ConnectorError):
    """Raised when a Redshift Data API query exceeds timeout_seconds."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="STATEMENT_TIMEOUT")


class UnsafeSqlError(RedWatchError):
    """Raised when non-read-only SQL or path traversal is detected."""

    def __init__(self, message: str) -> None:
        super().__init__(message, error_code="UNSAFE_SQL")
