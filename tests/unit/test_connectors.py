"""Unit tests for Redshift Data API connectors, SQL loader, and capabilities."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from botocore.exceptions import ClientError

from redwatch.config.schema import RedshiftConfig
from redwatch.connectors import (
    ProvisionedRedshiftConnector,
    ServerlessRedshiftConnector,
    create_redshift_connector,
    get_capability,
    load_sql,
    validate_read_only_sql,
)
from redwatch.types import AuthMode, RedshiftDeploymentType
from redwatch.utils.errors import (
    CollectorError,
    ConnectorError,
    InsufficientPermissionsError,
    StatementTimeoutError,
)
from redwatch.utils.retry import RetryPolicy


class _FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class _FakeDataApiClient:
    def __init__(self) -> None:
        self.executed: list[dict[str, Any]] = []
        self.describe_responses: list[dict[str, Any] | Exception] = []
        self.result_pages: dict[str | None, dict[str, Any]] = {}
        self.execute_side_effects: list[dict[str, Any] | Exception] = []

    def execute_statement(self, **kwargs: Any) -> dict[str, Any]:
        self.executed.append(kwargs)
        if self.execute_side_effects:
            nxt = self.execute_side_effects.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt
        return {"Id": "stmt-001"}

    def describe_statement(self, **kwargs: Any) -> dict[str, Any]:
        nxt = self.describe_responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt

    def get_statement_result(self, **kwargs: Any) -> dict[str, Any]:
        token = kwargs.get("NextToken")
        return self.result_pages[token]


def test_provisioned_connector_pagination_and_throttling_retry() -> None:
    client = _FakeDataApiClient()
    throttle_err = ClientError(
        {"Error": {"Code": "ThrottlingException", "Message": "Rate exceeded"}},
        "ExecuteStatement",
    )
    client.execute_side_effects = [throttle_err, {"Id": "stmt-paginated"}]
    client.describe_responses = [
        {"Status": "STARTED"},
        {"Status": "FINISHED", "HasResultSet": True, "ResultRows": 2},
    ]
    client.result_pages = {
        None: {
            "ColumnMetadata": [{"label": "schema_name"}, {"label": "size_mb"}],
            "Records": [[{"stringValue": "sales"}, {"longValue": 1024}]],
            "NextToken": "page-2",
        },
        "page-2": {
            "ColumnMetadata": [{"label": "schema_name"}, {"label": "size_mb"}],
            "Records": [[{"stringValue": "public"}, {"doubleValue": 512.5}]],
        },
    }

    clock = _FakeClock()
    cfg = RedshiftConfig(
        type=RedshiftDeploymentType.PROVISIONED,
        cluster_identifier="prod-rs",
        database="dev",
        authentication=AuthMode.IAM,
        db_user="monitor",
        poll_interval_seconds=0.2,
    )
    conn = ProvisionedRedshiftConnector(
        config=cfg,
        region="us-east-1",
        client=client,
        retry_policy=RetryPolicy(max_attempts=3, base_delay_seconds=0.1, jitter=False),
        sleep_fn=clock.sleep,
        monotonic_fn=clock.monotonic,
    )

    result = conn.run_query("SELECT 1", statement_name="test-stmt")
    assert len(client.executed) == 2
    assert client.executed[0]["ClusterIdentifier"] == "prod-rs"
    assert client.executed[0]["DbUser"] == "monitor"
    assert len(result.rows) == 2
    assert result.rows[0] == {"schema_name": "sales", "size_mb": 1024}
    assert result.rows[1] == {"schema_name": "public", "size_mb": 512.5}


def test_serverless_connector_and_empty_results() -> None:
    client = _FakeDataApiClient()
    client.describe_responses = [{"Status": "FINISHED", "HasResultSet": True, "ResultRows": 0}]
    client.result_pages = {None: {"ColumnMetadata": [{"name": "ok"}], "Records": []}}

    cfg = RedshiftConfig(
        type=RedshiftDeploymentType.SERVERLESS,
        workgroup_name="analytics-wg",
        database="dev",
        authentication=AuthMode.IAM,
    )
    conn = create_redshift_connector(cfg, region="ap-south-1", client=client)
    assert isinstance(conn, ServerlessRedshiftConnector)

    res = conn.run_query("SELECT 1 AS ok")
    assert client.executed[0]["WorkgroupName"] == "analytics-wg"
    assert res.rows == []


def test_connector_handles_timeout_and_permission_denied() -> None:
    client = _FakeDataApiClient()
    client.describe_responses = [
        {"Status": "RUNNING"},
        {"Status": "RUNNING"},
        {"Status": "RUNNING"},
    ]
    clock = _FakeClock()
    cfg = RedshiftConfig(
        type=RedshiftDeploymentType.SERVERLESS,
        workgroup_name="wg1",
        database="dev",
        query_timeout_seconds=5.0,
        poll_interval_seconds=3.0,
    )
    conn = ServerlessRedshiftConnector(
        config=cfg,
        region="us-east-1",
        client=client,
        sleep_fn=clock.sleep,
        monotonic_fn=clock.monotonic,
    )
    with pytest.raises(StatementTimeoutError):
        conn.run_query("SELECT 1")

    client2 = _FakeDataApiClient()
    client2.describe_responses = [
        {"Status": "FAILED", "Error": "ERROR: permission denied for relation svv_table_info"}
    ]
    conn2 = ServerlessRedshiftConnector(config=cfg, region="us-east-1", client=client2)
    with pytest.raises(InsufficientPermissionsError):
        conn2.run_query("SELECT * FROM svv_table_info")

    client3 = _FakeDataApiClient()
    client3.describe_responses = [{"Status": "ABORTED"}]
    conn3 = ServerlessRedshiftConnector(config=cfg, region="us-east-1", client=client3)
    with pytest.raises(ConnectorError, match="aborted"):
        conn3.run_query("SELECT 1")


def test_sql_loader_and_read_only_guard() -> None:
    sql_dir = Path(__file__).resolve().parents[2] / "sql"
    rendered = load_sql("storage.sql", params={"limit": 50}, sql_dir=sql_dir)
    assert "LIMIT 50" in rendered
    assert "svv_table_info" in rendered.lower()

    with pytest.raises(CollectorError, match="non-read-only"):
        validate_read_only_sql("DELETE FROM users WHERE id = 1")

    with pytest.raises(CollectorError, match="positive integer"):
        load_sql("storage.sql", params={"limit": 0}, sql_dir=sql_dir)

    assert get_capability("storage", RedshiftDeploymentType.PROVISIONED) is not None
    assert get_capability("query_performance", RedshiftDeploymentType.SERVERLESS) is not None
