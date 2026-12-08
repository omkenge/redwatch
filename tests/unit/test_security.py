"""Security tests for read-only SQL guardrails, redaction, and target validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from redwatch import (
    RedshiftDeploymentType,
    RedshiftTarget,
    UnsafeSqlError,
    load_sql,
    redact_query_text,
    redact_secrets,
    validate_read_only_sql,
)

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def test_sql_guardrails_block_writes_and_traversal() -> None:
    unsafe_queries = [
        "DELETE FROM users WHERE id = 1",
        "COPY users FROM 's3://bucket/data'",
        "UNLOAD ('SELECT 1') TO 's3://bucket/out'",
        "CALL admin_proc()",
        "SELECT * INTO new_table FROM users",
        "SELECT 1; DROP TABLE users",
        "SELECT '--' ; DELETE FROM users",
        "SET search_path TO public",
        "ANALYSE users",
        "   ",
    ]
    for sql in unsafe_queries:
        with pytest.raises(UnsafeSqlError):
            validate_read_only_sql(sql)

    validate_read_only_sql("WITH q AS (SELECT 1 AS ok) SELECT ok FROM q;")
    rendered = load_sql(
        "kpi.sql",
        params={"lookback_minutes": 60, "sla_us": 30_000_000, "high_scan_bytes": 1024},
        sql_dir=SQL_DIR,
    )
    assert "LIMIT" in rendered or "WITH query_detail_agg" in rendered

    with pytest.raises(UnsafeSqlError, match="traversal"):
        load_sql("../pyproject.toml", sql_dir=SQL_DIR)
    with pytest.raises(UnsafeSqlError, match="positive integer"):
        load_sql("storage.sql", params={"limit": 0}, sql_dir=SQL_DIR)


def test_redaction_scrubs_credentials_uris_and_escaped_quotes() -> None:
    sql = "SELECT 'it''s benign', 'super-secret-token' FROM t WHERE tag = $sec$hidden$sec$"
    cleaned = redact_query_text(sql, redact_literals=True)
    assert "super-secret-token" not in cleaned
    assert "hidden" not in cleaned

    uri = "redshift://admin:MyS3cretPass!@cluster.abc.ap-south-1.redshift.amazonaws.com:5439/dev"
    scrubbed_uri = redact_secrets(uri)
    assert "MyS3cretPass!" not in scrubbed_uri
    assert "[REDACTED]" in scrubbed_uri

    key_msg = "CREDENTIALS 'aws_access_key_id=AKIAIOSFODNN7EXAMPLE;token=secret123'"
    assert "AKIAIOSFODNN7EXAMPLE" not in redact_secrets(key_msg)
    assert "secret123" not in redact_secrets(key_msg)


def test_target_validation_rejects_unsafe_identifiers_and_bad_arns() -> None:
    with pytest.raises(ValueError):
        RedshiftTarget(
            deployment_type=RedshiftDeploymentType.PROVISIONED,
            cluster_identifier='prod" OR 1=1',
            db_user="monitor",
        )
    with pytest.raises(ValueError):
        RedshiftTarget(
            deployment_type=RedshiftDeploymentType.SERVERLESS,
            workgroup_name="wg1",
            secret_arn="not-a-valid-arn",
        )
