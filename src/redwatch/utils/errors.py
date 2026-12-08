"""Typed error hierarchy for RedWatch."""

from __future__ import annotations


class RedWatchError(Exception):
    """Base exception for all RedWatch errors."""

    error_code: str = "REDWATCH_ERROR"
    retryable: bool = False

    def __init__(
        self,
        message: str,
        *,
        error_code: str | None = None,
        retryable: bool | None = None,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        if error_code is not None:
            self.error_code = error_code
        if retryable is not None:
            self.retryable = retryable
        self.details: dict[str, object] = details or {}


class ConfigurationError(RedWatchError):
    """Raised when configuration loading, validation, or migration fails."""

    error_code = "CONFIG_ERROR"


class ConnectorError(RedWatchError):
    """Raised when communicating with Redshift or AWS control/data APIs fails."""

    error_code = "CONNECTOR_ERROR"


class ThrottlingError(ConnectorError):
    """Raised when an AWS API throttles requests."""

    error_code = "THROTTLING_ERROR"
    retryable = True


class InsufficientPermissionsError(ConnectorError):
    """Raised when IAM or database permissions are insufficient."""

    error_code = "INSUFFICIENT_PERMISSIONS"


class StatementTimeoutError(ConnectorError):
    """Raised when an asynchronous Redshift Data API statement times out."""

    error_code = "STATEMENT_TIMEOUT"
    retryable = True


class CollectorError(RedWatchError):
    """Raised when a collector fails validation or collection."""

    error_code = "COLLECTOR_ERROR"


class ProcessingError(RedWatchError):
    """Raised during metric normalization or aggregation."""

    error_code = "PROCESSING_ERROR"


class ExporterError(RedWatchError):
    """Raised when an exporter fails to publish metrics or records."""

    error_code = "EXPORTER_ERROR"


class DeploymentError(RedWatchError):
    """Raised during CLI infrastructure deployment, status, or uninstall."""

    error_code = "DEPLOYMENT_ERROR"
