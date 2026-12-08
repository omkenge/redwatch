"""Thread-safe Redshift connection manager (Data API, Direct psycopg, IAM, STS, Secrets)."""

from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from redwatch.config import AuthMethod, DeploymentType, RedwatchConfig, TransportMode
from redwatch.core.base import QueryExecutor
from redwatch.exceptions import (
    AuthenticationError,
    ConnectionError,
    OptionalDependencyError,
    PermissionError,
    QueryExecutionError,
    QueryTimeoutError,
    ThrottlingError,
)
from redwatch.redaction import get_logger, mask_secrets
from redwatch.sql.guard import validate_read_only_sql

logger = get_logger("connection")

_THROTTLING_CODES = frozenset(
    {
        "ThrottlingException",
        "Throttling",
        "TooManyRequestsException",
        "LimitExceededException",
        "ActiveStatementsExceededException",
    }
)
_AUTH_CODES = frozenset(
    {
        "InvalidClientTokenId",
        "UnrecognizedClientException",
        "ExpiredTokenException",
        "SignatureDoesNotMatch",
    }
)
_PERMISSION_CODES = frozenset({"AccessDeniedException", "AccessDenied", "UnauthorizedException"})


def _parse_data_api_field(field: dict[str, Any]) -> Any:
    if field.get("isNull"):
        return None
    for key in ("stringValue", "longValue", "doubleValue", "booleanValue", "blobValue"):
        if key in field:
            return field[key]
    return None


def create_aws_session(config: RedwatchConfig) -> boto3.Session:
    """Create a boto3 Session supporting local profiles and STS AssumeRole."""
    base_kwargs: dict[str, Any] = {"region_name": config.region}
    if config.profile:
        base_kwargs["profile_name"] = config.profile
    base_session = boto3.Session(**base_kwargs)

    if not config.assume_role_arn:
        return base_session

    try:
        sts = base_session.client("sts", region_name=config.region)
        assume_kwargs: dict[str, Any] = {
            "RoleArn": config.assume_role_arn,
            "RoleSessionName": "redwatch-observability",
        }
        if config.assume_role_external_id:
            assume_kwargs["ExternalId"] = config.assume_role_external_id
        creds = sts.assume_role(**assume_kwargs)["Credentials"]
        return boto3.Session(
            aws_access_key_id=creds["AccessKeyId"],
            aws_secret_access_key=creds["SecretAccessKey"],
            aws_session_token=creds["SessionToken"],
            region_name=config.region,
        )
    except (ClientError, BotoCoreError) as exc:
        raise AuthenticationError(
            f"STS AssumeRole failed: {mask_secrets(str(exc))}"
        ) from exc


class RedshiftConnection(QueryExecutor):
    """Unified Redshift query executor supporting Data API and direct psycopg connections."""

    def __init__(
        self,
        config: RedwatchConfig,
        *,
        session: boto3.Session | None = None,
        redshift_data_client: Any | None = None,
        cloudwatch_client: Any | None = None,
        redshift_client: Any | None = None,
        redshift_serverless_client: Any | None = None,
        direct_conn_factory: Callable[[], Any] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config
        self._session = session
        self._data_client = redshift_data_client
        self._cw_client = cloudwatch_client
        self._rs_client = redshift_client
        self._rss_client = redshift_serverless_client
        self._direct_conn_factory = direct_conn_factory
        self._direct_conn: Any | None = None
        self._sleep = sleep_fn
        self._monotonic = monotonic_fn
        self._lock = threading.RLock()
        self._cache: dict[str, tuple[float, Any]] = {}

    def _get_session(self) -> boto3.Session:
        if self._session is None:
            self._session = create_aws_session(self._config)
        return self._session

    @property
    def data_client(self) -> Any:
        if self._data_client is None:
            self._data_client = self._get_session().client(
                "redshift-data", region_name=self._config.region
            )
        return self._data_client

    @property
    def cloudwatch_client(self) -> Any:
        if self._cw_client is None:
            self._cw_client = self._get_session().client(
                "cloudwatch", region_name=self._config.region
            )
        return self._cw_client

    @property
    def redshift_client(self) -> Any:
        if self._rs_client is None:
            self._rs_client = self._get_session().client(
                "redshift", region_name=self._config.region
            )
        return self._rs_client

    @property
    def serverless_client(self) -> Any:
        if self._rss_client is None:
            self._rss_client = self._get_session().client(
                "redshift-serverless", region_name=self._config.region
            )
        return self._rss_client

    def cache_get(self, key: str) -> Any | None:
        ttl = self._config.cache_ttl_seconds
        if ttl <= 0:
            return None
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            expires_at, val = entry
            if self._monotonic() > expires_at:
                self._cache.pop(key, None)
                return None
            return val

    def cache_set(self, key: str, value: Any) -> None:
        ttl = self._config.cache_ttl_seconds
        if ttl <= 0:
            return
        with self._lock:
            self._cache[key] = (self._monotonic() + ttl, value)

    def clear_cache(self) -> None:
        with self._lock:
            self._cache.clear()

    def _classify_boto_error(self, exc: ClientError, op: str) -> Exception:
        code = str(exc.response.get("Error", {}).get("Code", "Unknown"))
        msg = mask_secrets(str(exc.response.get("Error", {}).get("Message", str(exc))))
        if code in _THROTTLING_CODES:
            return ThrottlingError(f"{op} throttled: {msg}", details={"aws_code": code})
        if code in _AUTH_CODES:
            return AuthenticationError(
                f"{op} authentication error: {msg}", details={"aws_code": code}
            )
        if code in _PERMISSION_CODES or "permission denied" in msg.lower():
            return PermissionError(f"{op} permission denied: {msg}", details={"aws_code": code})
        return QueryExecutionError(f"{op} failed ({code}): {msg}", details={"aws_code": code})

    def _retry_boto(self, op_name: str, fn: Callable[[], Any]) -> Any:
        policy = self._config.retry
        for attempt in range(1, policy.max_attempts + 1):
            try:
                return fn()
            except ClientError as exc:
                classified = self._classify_boto_error(exc, op_name)
                if not isinstance(classified, ThrottlingError) or attempt >= policy.max_attempts:
                    raise classified from exc
            except BotoCoreError as exc:
                raise ConnectionError(
                    f"{op_name} transport error: {mask_secrets(str(exc))}"
                ) from exc

            delay = min(policy.max_delay_seconds, policy.base_delay_seconds * (2 ** (attempt - 1)))
            delay *= 0.75 + random.random() * 0.5  # noqa: S311
            self._sleep(delay)
        raise ThrottlingError(f"{op_name} exceeded max retries")

    def _get_direct_connection(self) -> Any:
        with self._lock:
            if self._direct_conn is not None:
                return self._direct_conn
            if self._direct_conn_factory is not None:
                self._direct_conn = self._direct_conn_factory()
                return self._direct_conn

            password = self._config.password.get_secret_value() if self._config.password else ""
            try:
                import psycopg

                conn = psycopg.connect(
                    host=self._config.host,
                    port=self._config.port,
                    dbname=self._config.database,
                    user=self._config.user,
                    password=password,
                    connect_timeout=int(self._config.query_timeout_seconds),
                    options="-c default_transaction_read_only=on"
                    if self._config.read_only
                    else None,
                )
                self._direct_conn = conn
                return conn
            except ImportError:
                pass

            try:
                import psycopg2

                conn = psycopg2.connect(
                    host=self._config.host,
                    port=self._config.port,
                    dbname=self._config.database,
                    user=self._config.user,
                    password=password,
                    connect_timeout=int(self._config.query_timeout_seconds),
                )
                if self._config.read_only:
                    conn.set_session(readonly=True, autocommit=True)
                self._direct_conn = conn
                return conn
            except ImportError as exc:
                raise OptionalDependencyError(
                    "Direct Redshift host/password connections require 'psycopg' or 'psycopg2'. "
                    "Install with: pip install 'redwatch[direct]'"
                ) from exc
            except Exception as exc:  # noqa: BLE001
                raise ConnectionError(
                    f"Direct Redshift connection failed: {mask_secrets(str(exc))}"
                ) from exc

    def _execute_direct(self, sql: str) -> list[dict[str, Any]]:
        conn = self._get_direct_connection()
        try:
            with self._lock, conn.cursor() as cur:
                cur.execute(sql)
                if cur.description is None:
                    return []
                cols = [desc[0] for desc in cur.description]
                return [dict(zip(cols, row, strict=False)) for row in cur.fetchall()]
        except Exception as exc:  # noqa: BLE001
            msg = mask_secrets(str(exc))
            if "permission denied" in msg.lower():
                raise PermissionError(f"Redshift SQL permission denied: {msg}") from exc
            if "timeout" in msg.lower() or "canceled" in msg.lower():
                raise QueryTimeoutError(f"Redshift query timed out: {msg}") from exc
            raise QueryExecutionError(f"Redshift query failed: {msg}") from exc

    def _execute_data_api(
        self,
        sql: str,
        *,
        statement_name: str | None = None,
        timeout_seconds: float | None = None,
    ) -> list[dict[str, Any]]:
        kwargs: dict[str, Any] = {"Database": self._config.database, "Sql": sql}
        if self._config.deployment_type == DeploymentType.PROVISIONED:
            kwargs["ClusterIdentifier"] = self._config.cluster_identifier
            if self._config.auth == AuthMethod.IAM and (self._config.db_user or self._config.user):
                kwargs["DbUser"] = self._config.db_user or self._config.user
        else:
            kwargs["WorkgroupName"] = self._config.workgroup_name
        if self._config.auth == AuthMethod.SECRETS_MANAGER and self._config.secret_arn:
            kwargs["SecretArn"] = self._config.secret_arn
        if statement_name:
            kwargs["StatementName"] = statement_name

        resp = self._retry_boto(
            "execute_statement", lambda: self.data_client.execute_statement(**kwargs)
        )
        stmt_id = str(resp.get("Id", ""))
        if not stmt_id:
            raise QueryExecutionError("Redshift Data API returned no StatementId")

        deadline = self._monotonic() + (timeout_seconds or self._config.query_timeout_seconds)
        poll_interval = self._config.poll_interval_seconds
        while True:
            desc = self._retry_boto(
                "describe_statement", lambda: self.data_client.describe_statement(Id=stmt_id)
            )
            status = str(desc.get("Status", "")).upper()
            if status == "FINISHED":
                break
            if status == "FAILED":
                err = mask_secrets(str(desc.get("Error", "Unknown SQL error")))
                if "permission denied" in err.lower():
                    raise PermissionError(f"Redshift SQL permission denied: {err}")
                raise QueryExecutionError(f"Redshift SQL failed: {err}")
            if status == "ABORTED":
                raise QueryExecutionError(f"Redshift statement {stmt_id} aborted")
            if self._monotonic() >= deadline:
                raise QueryTimeoutError(
                    f"Timed out waiting for Redshift statement {stmt_id} (last status: {status})"
                )
            self._sleep(poll_interval)
            poll_interval = min(5.0, poll_interval * 1.5)

        if not desc.get("HasResultSet", True):
            return []

        columns: list[str] = []
        rows: list[dict[str, Any]] = []
        next_token: str | None = None
        while True:
            page_kwargs: dict[str, Any] = {"Id": stmt_id}
            if next_token:
                page_kwargs["NextToken"] = next_token

            def _fetch(pk: dict[str, Any] = page_kwargs) -> dict[str, Any]:
                res: dict[str, Any] = self.data_client.get_statement_result(**pk)
                return res

            page = self._retry_boto("get_statement_result", _fetch)
            if not columns:
                columns = [
                    str(col.get("label") or col.get("name") or f"col_{idx}")
                    for idx, col in enumerate(page.get("ColumnMetadata", []))
                ]
            for record in page.get("Records", []):
                rows.append(
                    {
                        columns[idx]: _parse_data_api_field(field)
                        for idx, field in enumerate(record)
                        if idx < len(columns)
                    }
                )
            next_token = page.get("NextToken")
            if not next_token:
                break
        return rows

    def execute_read_only(
        self,
        sql: str,
        *,
        statement_name: str | None = None,
        timeout_seconds: float | None = None,
        allow_explain: bool = False,
    ) -> list[dict[str, Any]]:
        """Validate read-only SQL and execute over Data API or direct psycopg connection."""
        if self._config.read_only:
            validate_read_only_sql(sql, allow_explain=allow_explain)
        logger.debug("Executing Redshift SQL statement=%s", statement_name or "ad-hoc")
        if self._config.transport == TransportMode.DIRECT:
            return self._execute_direct(sql)
        return self._execute_data_api(
            sql, statement_name=statement_name, timeout_seconds=timeout_seconds
        )

    def test_connection(self) -> bool:
        """Verify Redshift connectivity with a lightweight SELECT 1 probe."""
        rows = self.execute_read_only("SELECT 1 AS ok", statement_name="redwatch-ping")
        return bool(rows)

    def close(self) -> None:
        """Close any direct database connection and clear cached results."""
        with self._lock:
            if self._direct_conn is not None:
                try:
                    self._direct_conn.close()
                finally:
                    self._direct_conn = None
            self._cache.clear()
