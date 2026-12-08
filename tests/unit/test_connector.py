"""Unit tests for RedshiftDataApiConnector retries, pagination, and errors."""

from __future__ import annotations

from typing import Any

import pytest
from botocore.exceptions import ClientError

from redwatch.connector import RedshiftDataApiConnector
from redwatch.errors import (
    ConnectorError,
    InsufficientPermissionsError,
    StatementTimeoutError,
)
from redwatch.models import AuthMode, RedshiftDeploymentType, RedshiftTarget


class _FakeClock:
    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


class _FakeDataApi:
    def __init__(self) -> None:
        self.executed: list[dict[str, Any]] = []
        self.execute_side_effects: list[dict[str, Any] | Exception] = []
        self.describe_responses: list[dict[str, Any]] = []
        self.result_pages: dict[str | None, dict[str, Any]] = {}

    def execute_statement(self, **kwargs: Any) -> dict[str, Any]:
        self.executed.append(kwargs)
        if self.execute_side_effects:
            nxt = self.execute_side_effects.pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt
        return {"Id": "stmt-1"}

    def describe_statement(self, **kwargs: Any) -> dict[str, Any]:
        return self.describe_responses.pop(0)

    def get_statement_result(self, **kwargs: Any) -> dict[str, Any]:
        return self.result_pages[kwargs.get("NextToken")]


def test_connector_retries_throttling_and_paginates() -> None:
    api = _FakeDataApi()
    api.execute_side_effects = [
        ClientError(
            {"Error": {"Code": "ThrottlingException", "Message": "Slow down"}},
            "ExecuteStatement",
        ),
        {"Id": "stmt-paginated"},
    ]
    api.describe_responses = [
        {"Status": "STARTED"},
        {"Status": "FINISHED", "HasResultSet": True, "ResultRows": 2},
    ]
    api.result_pages = {
        None: {
            "ColumnMetadata": [{"label": "schema_name"}, {"label": "size_mb"}],
            "Records": [[{"stringValue": "sales"}, {"longValue": 1024}]],
            "NextToken": "p2",
        },
        "p2": {
            "ColumnMetadata": [{"label": "schema_name"}, {"label": "size_mb"}],
            "Records": [[{"stringValue": "public"}, {"doubleValue": 512.5}]],
        },
    }
    clock = _FakeClock()
    target = RedshiftTarget(
        deployment_type=RedshiftDeploymentType.PROVISIONED,
        cluster_identifier="prod-rs",
        database="dev",
        authentication=AuthMode.IAM,
        db_user="monitor",
        poll_interval_seconds=0.2,
    )
    conn = RedshiftDataApiConnector(
        target,
        client=api,
        base_delay_seconds=0.1,
        sleep_fn=clock.sleep,
        monotonic_fn=clock.monotonic,
    )
    res = conn.run_query("SELECT 1", statement_name="probe")
    assert len(api.executed) == 2
    assert res.rows == [
        {"schema_name": "sales", "size_mb": 1024},
        {"schema_name": "public", "size_mb": 512.5},
    ]


def test_connector_timeout_aborted_and_permission_denied() -> None:
    clock = _FakeClock()
    target = RedshiftTarget(
        deployment_type=RedshiftDeploymentType.SERVERLESS,
        workgroup_name="wg-1",
        database="dev",
        query_timeout_seconds=5.0,
        poll_interval_seconds=3.0,
    )

    api_timeout = _FakeDataApi()
    api_timeout.describe_responses = [
        {"Status": "RUNNING"},
        {"Status": "RUNNING"},
        {"Status": "RUNNING"},
    ]
    conn_timeout = RedshiftDataApiConnector(
        target, client=api_timeout, sleep_fn=clock.sleep, monotonic_fn=clock.monotonic
    )
    with pytest.raises(StatementTimeoutError):
        conn_timeout.run_query("SELECT 1")

    api_perm = _FakeDataApi()
    api_perm.describe_responses = [
        {"Status": "FAILED", "Error": "ERROR: permission denied for relation svv_table_info"}
    ]
    with pytest.raises(InsufficientPermissionsError):
        RedshiftDataApiConnector(target, client=api_perm).run_query("SELECT * FROM svv_table_info")

    api_aborted = _FakeDataApi()
    api_aborted.describe_responses = [{"Status": "ABORTED"}]
    with pytest.raises(ConnectorError, match="aborted"):
        RedshiftDataApiConnector(target, client=api_aborted).run_query("SELECT 1")
