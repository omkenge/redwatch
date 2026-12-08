"""Unit tests for connection handling, auth/permission errors, capabilities, and safety."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest
from botocore.exceptions import ClientError

from redwatch import (
    AuthenticationError,
    CapabilityStatus,
    ConfigurationError,
    ConnectionError,
    DeploymentType,
    PermissionError,
    QueryExecutionError,
    QueryTimeoutError,
    ReadOnlyViolationError,
    RedshiftWatch,
    UnsupportedCapabilityError,
)
from redwatch.config import RedwatchConfig
from redwatch.core.connection import RedshiftConnection
from redwatch.redaction import RedactingLogFilter, mask_secrets, redact_sql
from redwatch.sql.guard import validate_identifier, validate_read_only_sql


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def monotonic(self) -> float:
        return self.now

    def sleep(self, sec: float) -> None:
        self.now += sec


def test_read_only_sql_and_identifier_guardrails() -> None:
    unsafe = [
        "DELETE FROM orders",
        "VACUUM orders",
        "ANALYZE orders",
        "CANCEL 123",
        "COPY t FROM 's3://b/k'",
        "SELECT 1; DROP TABLE orders",
        "SELECT * INTO new_t FROM orders",
        "   ",
    ]
    for sql in unsafe:
        with pytest.raises(ReadOnlyViolationError):
            validate_read_only_sql(sql)

    validate_read_only_sql("SELECT query_id FROM sys_query_history LIMIT 10;")
    validate_read_only_sql("EXPLAIN SELECT 1", allow_explain=True)

    assert validate_identifier("public") == "public"
    with pytest.raises(ReadOnlyViolationError):
        validate_identifier("public; DROP TABLE x")


def test_secret_masking_and_log_filter() -> None:
    sql = (
        "SELECT 'it''s ok', 'secret-val' FROM t "
        "CREDENTIALS 'aws_access_key_id=AKIAIOSFODNN7EXAMPLE'"
    )
    masked = redact_sql(sql, redact_literals=True)
    assert "secret-val" not in masked
    assert "AKIAIOSFODNN7EXAMPLE" not in masked

    uri = "redshift://admin:MyPass123@host.example.com:5439/dev"
    assert "MyPass123" not in mask_secrets(uri)

    rec = logging.LogRecord(
        "redwatch.test", logging.INFO, __file__, 1, "password=abc token=xyz", (), None
    )
    RedactingLogFilter().filter(rec)
    assert "abc" not in str(rec.msg)
    assert "xyz" not in str(rec.msg)


def test_connection_errors_auth_permissions_timeout_and_direct() -> None:
    with pytest.raises(ConfigurationError):
        RedshiftWatch(auth="password", host="only-host")

    clock = _Clock()
    cfg = RedwatchConfig(
        deployment_type=DeploymentType.PROVISIONED,
        cluster_identifier="prod-rs",
        db_user="monitor",
        poll_interval_seconds=3.0,
        query_timeout_seconds=5.0,
    )

    # Auth error
    auth_client = MagicMock()
    auth_client.execute_statement.side_effect = ClientError(
        {"Error": {"Code": "ExpiredTokenException", "Message": "Token expired"}}, "ExecuteStatement"
    )
    conn_auth = RedshiftConnection(cfg, redshift_data_client=auth_client)
    with pytest.raises(AuthenticationError):
        conn_auth.test_connection()

    # Permission error
    perm_client = MagicMock()
    perm_client.execute_statement.return_value = {"Id": "s1"}
    perm_client.describe_statement.return_value = {
        "Status": "FAILED",
        "Error": "permission denied for relation svv_table_info",
    }
    conn_perm = RedshiftConnection(cfg, redshift_data_client=perm_client)
    with pytest.raises(PermissionError):
        conn_perm.execute_read_only("SELECT 1 FROM svv_table_info")

    # Timeout
    to_client = MagicMock()
    to_client.execute_statement.return_value = {"Id": "s2"}
    to_client.describe_statement.return_value = {"Status": "RUNNING"}
    conn_to = RedshiftConnection(
        cfg, redshift_data_client=to_client, sleep_fn=clock.sleep, monotonic_fn=clock.monotonic
    )
    with pytest.raises(QueryTimeoutError):
        conn_to.execute_read_only("SELECT 1")

    # Direct psycopg-style mock connection
    direct_cfg = RedwatchConfig(
        host="h1", user="u1", password="p1", database="dev", auth="password"
    )
    fake_cur = MagicMock()
    fake_cur.description = [("ok",)]
    fake_cur.fetchall.return_value = [(1,)]
    fake_db = MagicMock()
    fake_db.cursor.return_value.__enter__.return_value = fake_cur
    conn_direct = RedshiftConnection(direct_cfg, direct_conn_factory=lambda: fake_db)
    assert conn_direct.test_connection() is True
    conn_direct.close()
    fake_db.close.assert_called_once()


def test_serverless_vs_provisioned_capabilities_and_errors() -> None:
    data_client = MagicMock()
    data_client.execute_statement.return_value = {"Id": "s1"}
    data_client.describe_statement.return_value = {"Status": "FINISHED", "HasResultSet": True}
    data_client.get_statement_result.return_value = {
        "ColumnMetadata": [{"label": "ok"}],
        "Records": [[{"longValue": 1}]],
    }

    cw_client = MagicMock()
    cw_client.get_metric_statistics.return_value = {"Datapoints": []}

    with RedshiftWatch(
        workgroup_name="wg-1",
        deployment_type="serverless",
        region="ap-south-1",
        connection=RedshiftConnection(
            RedwatchConfig(
                deployment_type=DeploymentType.SERVERLESS,
                workgroup_name="wg-1",
                region="ap-south-1",
            ),
            redshift_data_client=data_client,
            cloudwatch_client=cw_client,
        ),
    ) as rw:
        caps = rw.get_capabilities(probe_permissions=True)
        assert caps.views["stl_wlm_query"].status == CapabilityStatus.UNSUPPORTED
        assert caps.views["sys_query_history"].status == CapabilityStatus.SUPPORTED

        with pytest.raises(UnsupportedCapabilityError):
            rw.get_cpu_utilization()
        with pytest.raises(UnsupportedCapabilityError):
            rw.get_storage_utilization()
        with pytest.raises(UnsupportedCapabilityError):
            rw.get_wlm_metrics()
        with pytest.raises(QueryExecutionError):
            # Missing query in lookup
            data_client.get_statement_result.return_value = {"ColumnMetadata": [], "Records": []}
            rw.analyze_query(99999)

    assert ConnectionError is not None
