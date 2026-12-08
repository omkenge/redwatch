"""Lightweight async Amazon Redshift Data API connector."""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from redwatch.errors import (
    ConnectorError,
    InsufficientPermissionsError,
    StatementTimeoutError,
    ThrottlingError,
)
from redwatch.models import AuthMode, RedshiftDeploymentType, RedshiftTarget
from redwatch.redaction import redact_secrets
from redwatch.sql_guard import validate_read_only_sql

_THROTTLING_CODES = frozenset(
    {
        "ThrottlingException",
        "Throttling",
        "TooManyRequestsException",
        "LimitExceededException",
        "ActiveStatementsExceededException",
    }
)
_PERMISSION_CODES = frozenset({"AccessDeniedException", "UnauthorizedException"})


@dataclass(frozen=True)
class QueryResult:
    """Normalized result rows returned by Redshift Data API."""

    statement_id: str
    columns: list[str]
    rows: list[dict[str, Any]]
    total_rows: int


def _parse_field(field: dict[str, Any]) -> Any:
    if field.get("isNull"):
        return None
    for key in ("stringValue", "longValue", "doubleValue", "booleanValue", "blobValue"):
        if key in field:
            return field[key]
    return None


def _classify_error(exc: ClientError, context_msg: str) -> ConnectorError:
    code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
    msg = redact_secrets(str(exc.response.get("Error", {}).get("Message", str(exc))))
    if code in _THROTTLING_CODES:
        return ThrottlingError(f"{context_msg}: {msg}")
    if code in _PERMISSION_CODES or "permission denied" in msg.lower():
        return InsufficientPermissionsError(f"{context_msg}: {msg}")
    return ConnectorError(f"{context_msg} ({code}): {msg}")


class RedshiftDataApiConnector:
    """Executes read-only SQL queries via AWS Redshift Data API (Provisioned & Serverless)."""

    def __init__(
        self,
        target: RedshiftTarget,
        *,
        client: Any | None = None,
        profile: str | None = None,
        max_retries: int = 4,
        base_delay_seconds: float = 0.5,
        sleep_fn: Callable[[float], None] = time.sleep,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._target = target
        if client is not None:
            self._client = client
        else:
            session = boto3.Session(region_name=target.region, profile_name=profile)
            self._client = session.client("redshift-data", region_name=target.region)
        self._max_retries = max(1, max_retries)
        self._base_delay = base_delay_seconds
        self._sleep = sleep_fn
        self._monotonic = monotonic_fn

    def _retry(self, op_name: str, fn: Callable[[], Any]) -> Any:
        for attempt in range(1, self._max_retries + 1):
            try:
                return fn()
            except ClientError as exc:
                classified = _classify_error(exc, f"Redshift Data API {op_name} failed")
                if not isinstance(classified, ThrottlingError) or attempt >= self._max_retries:
                    raise classified from exc
            except BotoCoreError as exc:
                raise ConnectorError(
                    f"Redshift Data API {op_name} transport error: {redact_secrets(str(exc))}"
                ) from exc

            delay = min(10.0, self._base_delay * (2 ** (attempt - 1)))
            delay *= 0.75 + random.random() * 0.5  # noqa: S311
            self._sleep(delay)
        raise ConnectorError(f"Redshift Data API {op_name} failed after retries")

    def _execute_kwargs(self, sql: str, statement_name: str | None) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "Database": self._target.database,
            "Sql": sql,
        }
        if self._target.deployment_type == RedshiftDeploymentType.PROVISIONED:
            kwargs["ClusterIdentifier"] = self._target.cluster_identifier
            if self._target.authentication == AuthMode.IAM and self._target.db_user:
                kwargs["DbUser"] = self._target.db_user
        else:
            kwargs["WorkgroupName"] = self._target.workgroup_name

        if self._target.authentication == AuthMode.SECRETS_MANAGER and self._target.secret_arn:
            kwargs["SecretArn"] = self._target.secret_arn
        if statement_name:
            kwargs["StatementName"] = statement_name
        return kwargs

    def run_query(
        self,
        sql: str,
        *,
        statement_name: str | None = None,
        timeout_seconds: float | None = None,
    ) -> QueryResult:
        """Validate read-only SQL, submit asynchronously, poll, and return paginated rows."""
        validate_read_only_sql(sql)
        kwargs = self._execute_kwargs(sql, statement_name)
        resp: dict[str, Any] = self._retry(
            "execute_statement",
            lambda: self._client.execute_statement(**kwargs),
        )
        stmt_id = str(resp.get("Id", ""))
        if not stmt_id:
            raise ConnectorError("Redshift Data API returned no StatementId")

        deadline = self._monotonic() + (timeout_seconds or self._target.query_timeout_seconds)
        poll_interval = self._target.poll_interval_seconds
        while True:
            desc: dict[str, Any] = self._retry(
                "describe_statement",
                lambda: self._client.describe_statement(Id=stmt_id),
            )
            status = str(desc.get("Status", "")).upper()
            if status == "FINISHED":
                break
            if status == "FAILED":
                err = redact_secrets(str(desc.get("Error", "Unknown SQL failure")))
                if "permission denied" in err.lower():
                    raise InsufficientPermissionsError(f"Redshift SQL permission denied: {err}")
                raise ConnectorError(f"Redshift SQL failed: {err}")
            if status == "ABORTED":
                raise ConnectorError(f"Redshift statement {stmt_id} was aborted")
            if self._monotonic() >= deadline:
                raise StatementTimeoutError(
                    f"Timed out waiting for Redshift statement {stmt_id} (last status: {status})"
                )
            self._sleep(poll_interval)
            poll_interval = min(5.0, poll_interval * 1.5)

        if not desc.get("HasResultSet", True):
            return QueryResult(statement_id=stmt_id, columns=[], rows=[], total_rows=0)

        columns: list[str] = []
        rows: list[dict[str, Any]] = []
        next_token: str | None = None
        total_rows = int(desc.get("ResultRows", 0) or 0)

        while True:
            page_kwargs: dict[str, Any] = {"Id": stmt_id}
            if next_token:
                page_kwargs["NextToken"] = next_token

            def _fetch(pk: dict[str, Any] = page_kwargs) -> dict[str, Any]:
                res: dict[str, Any] = self._client.get_statement_result(**pk)
                return res

            page = self._retry("get_statement_result", _fetch)
            if not columns:
                columns = [
                    str(col.get("label") or col.get("name") or f"col_{idx}")
                    for idx, col in enumerate(page.get("ColumnMetadata", []))
                ]
            for record in page.get("Records", []):
                rows.append(
                    {
                        columns[idx]: _parse_field(field)
                        for idx, field in enumerate(record)
                        if idx < len(columns)
                    }
                )
            next_token = page.get("NextToken")
            if not next_token:
                break

        return QueryResult(
            statement_id=stmt_id,
            columns=columns,
            rows=rows,
            total_rows=total_rows or len(rows),
        )
