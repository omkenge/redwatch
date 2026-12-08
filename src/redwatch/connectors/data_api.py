"""Amazon Redshift Data API connectors for Provisioned and Serverless deployments."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from redwatch.config.schema import RedshiftConfig
from redwatch.core.interfaces import QueryExecutionResult, RedshiftConnector
from redwatch.types import AuthMode, RedshiftDeploymentType
from redwatch.utils.errors import (
    ConnectorError,
    InsufficientPermissionsError,
    StatementTimeoutError,
    ThrottlingError,
)
from redwatch.utils.logging import get_logger
from redwatch.utils.retry import RetryPolicy, retry_call

logger = get_logger("connectors.data_api")

_THROTTLING_CODES = frozenset(
    {
        "ThrottlingException",
        "Throttling",
        "TooManyRequestsException",
        "LimitExceededException",
        "ActiveStatementsExceededException",
    }
)
_PERMISSION_CODES = frozenset(
    {
        "AccessDeniedException",
        "UnauthorizedException",
        "ValidationException",
    }
)


def _extract_error_code(exc: ClientError) -> str:
    return str(exc.response.get("Error", {}).get("Code", "Unknown"))


def _classify_client_error(exc: ClientError, context_msg: str) -> ConnectorError:
    code = _extract_error_code(exc)
    msg = str(exc.response.get("Error", {}).get("Message", str(exc)))
    if code in _THROTTLING_CODES:
        return ThrottlingError(f"{context_msg}: {msg}", details={"aws_code": code})
    if code in _PERMISSION_CODES or "permission denied" in msg.lower():
        return InsufficientPermissionsError(f"{context_msg}: {msg}", details={"aws_code": code})
    return ConnectorError(f"{context_msg}: {msg}", details={"aws_code": code})


def _parse_data_api_field(field: dict[str, Any]) -> Any:
    """Convert a Redshift Data API Field dict into a native Python value."""
    if field.get("isNull"):
        return None
    for key in ("stringValue", "longValue", "doubleValue", "booleanValue", "blobValue"):
        if key in field:
            return field[key]
    return None


class BaseDataApiConnector(RedshiftConnector):
    """Base asynchronous Redshift Data API connector with retry, polling, and pagination."""

    def __init__(
        self,
        *,
        config: RedshiftConfig,
        region: str,
        client: Any | None = None,
        retry_policy: RetryPolicy | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._region = region
        self._client = client or boto3.client("redshift-data", region_name=region)
        self._retry_policy = retry_policy or RetryPolicy()
        self._sleep = sleep_fn
        self._monotonic = monotonic_fn
        self._connected = False

    def _build_execute_kwargs(self, sql: str, statement_name: str | None) -> dict[str, Any]:
        raise NotImplementedError

    def _call_with_retry(self, op_name: str, fn: Callable[[], Any]) -> Any:
        def _wrapped() -> Any:
            try:
                return fn()
            except ClientError as exc:
                raise _classify_client_error(exc, f"Redshift Data API {op_name} failed") from exc
            except BotoCoreError as exc:
                raise ConnectorError(f"Redshift Data API {op_name} transport error: {exc}") from exc

        return retry_call(
            _wrapped,
            is_retryable=lambda exc: isinstance(exc, ThrottlingError),
            policy=self._retry_policy,
            sleep_fn=self._sleep,
            on_retry=lambda attempt, exc, delay: logger.warning(
                "Retrying throttled Redshift Data API call",
                extra={"operation": op_name, "attempt": attempt, "delay_seconds": round(delay, 3)},
            ),
        )

    def connect(self) -> None:
        """Verify Redshift Data API connectivity using a lightweight SELECT 1 probe."""
        res = self.run_query("SELECT 1 AS ok", statement_name="redwatch-connectivity-probe")
        if not res.rows:
            raise ConnectorError("Redshift connectivity probe returned no rows")
        self._connected = True

    def execute_query(
        self,
        sql: str,
        *,
        statement_name: str | None = None,
        timeout_seconds: float | None = None,
    ) -> str:
        """Submit SQL asynchronously to Redshift Data API and return StatementId."""
        kwargs = self._build_execute_kwargs(sql, statement_name)
        resp = self._call_with_retry(
            "execute_statement",
            lambda: self._client.execute_statement(**kwargs),
        )
        statement_id = str(resp.get("Id", ""))
        if not statement_id:
            raise ConnectorError("Redshift Data API execute_statement returned no StatementId")
        return statement_id

    def get_query_status(self, statement_id: str) -> dict[str, Any]:
        """Describe asynchronous statement status."""
        resp: dict[str, Any] = self._call_with_retry(
            "describe_statement",
            lambda: self._client.describe_statement(Id=statement_id),
        )
        return resp

    def fetch_results(
        self,
        statement_id: str,
        *,
        timeout_seconds: float | None = None,
    ) -> QueryExecutionResult:
        """Poll until FINISHED, handle errors/timeouts, and fetch all paginated rows."""
        deadline = self._monotonic() + (timeout_seconds or self._config.query_timeout_seconds)
        poll_interval = self._config.poll_interval_seconds

        while True:
            desc = self.get_query_status(statement_id)
            status = str(desc.get("Status", "")).upper()
            if status == "FINISHED":
                break
            if status == "FAILED":
                err = str(desc.get("Error", "Unknown SQL execution failure"))
                if "permission denied" in err.lower():
                    raise InsufficientPermissionsError(
                        f"Redshift SQL permission error: {err}",
                        details={"statement_id": statement_id},
                    )
                raise ConnectorError(
                    f"Redshift SQL failed: {err}",
                    details={"statement_id": statement_id},
                )
            if status == "ABORTED":
                raise ConnectorError(
                    f"Redshift statement {statement_id} was aborted",
                    details={"statement_id": statement_id},
                )
            if self._monotonic() >= deadline:
                raise StatementTimeoutError(
                    f"Timed out waiting for Redshift statement {statement_id} "
                    f"(last status: {status})",
                    details={"statement_id": statement_id, "status": status},
                )
            self._sleep(poll_interval)
            poll_interval = min(5.0, poll_interval * 1.5)

        if not desc.get("HasResultSet", True):
            return QueryExecutionResult(
                statement_id=statement_id, columns=[], rows=[], total_rows=0
            )

        columns: list[str] = []
        rows: list[dict[str, Any]] = []
        next_token: str | None = None
        total_rows = int(desc.get("ResultRows", 0) or 0)

        while True:
            page_kwargs: dict[str, Any] = {"Id": statement_id}
            if next_token:
                page_kwargs["NextToken"] = next_token

            def _fetch_page(pk: dict[str, Any] = page_kwargs) -> Any:
                return self._client.get_statement_result(**pk)

            page = self._call_with_retry("get_statement_result", _fetch_page)
            if not columns:
                columns = [
                    str(col.get("label") or col.get("name") or f"col_{idx}")
                    for idx, col in enumerate(page.get("ColumnMetadata", []))
                ]
            for record in page.get("Records", []):
                row_dict = {
                    columns[idx]: _parse_data_api_field(field)
                    for idx, field in enumerate(record)
                    if idx < len(columns)
                }
                rows.append(row_dict)
            next_token = page.get("NextToken")
            if not next_token:
                break

        return QueryExecutionResult(
            statement_id=statement_id,
            columns=columns,
            rows=rows,
            total_rows=total_rows or len(rows),
        )

    def close(self) -> None:
        self._connected = False


class ProvisionedRedshiftConnector(BaseDataApiConnector):
    """Redshift Data API connector for Amazon Redshift Provisioned clusters."""

    @property
    def deployment_type(self) -> RedshiftDeploymentType:
        return RedshiftDeploymentType.PROVISIONED

    def _build_execute_kwargs(self, sql: str, statement_name: str | None) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "ClusterIdentifier": self._config.cluster_identifier,
            "Database": self._config.database,
            "Sql": sql,
        }
        if statement_name:
            kwargs["StatementName"] = statement_name
        if self._config.authentication == AuthMode.SECRETS_MANAGER:
            kwargs["SecretArn"] = self._config.secret_arn
        elif self._config.db_user:
            kwargs["DbUser"] = self._config.db_user
        return kwargs


class ServerlessRedshiftConnector(BaseDataApiConnector):
    """Redshift Data API connector for Amazon Redshift Serverless workgroups."""

    @property
    def deployment_type(self) -> RedshiftDeploymentType:
        return RedshiftDeploymentType.SERVERLESS

    def _build_execute_kwargs(self, sql: str, statement_name: str | None) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "WorkgroupName": self._config.workgroup_name,
            "Database": self._config.database,
            "Sql": sql,
        }
        if statement_name:
            kwargs["StatementName"] = statement_name
        if self._config.authentication == AuthMode.SECRETS_MANAGER and self._config.secret_arn:
            kwargs["SecretArn"] = self._config.secret_arn
        return kwargs


def create_redshift_connector(
    config: RedshiftConfig,
    *,
    region: str,
    client: Any | None = None,
) -> RedshiftConnector:
    """Factory returning the appropriate RedshiftConnector for the configured deployment type."""
    if config.type == RedshiftDeploymentType.PROVISIONED:
        return ProvisionedRedshiftConnector(config=config, region=region, client=client)
    return ServerlessRedshiftConnector(config=config, region=region, client=client)
