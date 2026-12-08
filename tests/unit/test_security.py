"""Security regression tests for SQL guardrails, redaction, IaC policies, and validation."""

from __future__ import annotations

import io
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pyarrow.parquet as pq
import pytest
from botocore.exceptions import ClientError

from redwatch.cli.deployer import ensure_artifact_bucket
from redwatch.config import build_default_config, load_config_from_dict
from redwatch.config.schema import S3ExporterConfig
from redwatch.connectors import load_sql, validate_read_only_sql
from redwatch.core import (
    BaseCollector,
    CollectorContext,
    CollectorRegistry,
    ExporterRegistry,
    MetricRecord,
    MetricUnit,
    MonitoringEngine,
    RecordType,
)
from redwatch.exporters import S3Exporter
from redwatch.integrations.glue import GlueIcebergConfig
from redwatch.integrations.glue.iceberg_job import (
    build_iceberg_spark_session,
    run_iceberg_lifecycle_demo,
)
from redwatch.utils.errors import CollectorError, ConfigurationError, ExporterError
from redwatch.utils.logging import JsonFormatter, RedactingFormatter
from redwatch.utils.redaction import redact_query_text, redact_secrets

ROOT = Path(__file__).resolve().parents[2]


def test_sql_guardrails_block_bypass_vectors() -> None:
    unsafe_queries = [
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
        with pytest.raises(CollectorError):
            validate_read_only_sql(sql)

    # Valid CTE + trailing semicolon must still pass
    validate_read_only_sql("WITH q AS (SELECT 1 AS ok) SELECT ok FROM q;")

    sql_dir = ROOT / "sql"
    with pytest.raises(CollectorError, match="traversal"):
        load_sql("../pyproject.toml", sql_dir=sql_dir)
    with pytest.raises(CollectorError, match="traversal"):
        load_sql("/etc/passwd", sql_dir=sql_dir)


def test_redaction_handles_escaped_quotes_uris_and_dollar_quotes() -> None:
    # Regression test for SQL '' escaped single-quote bypass
    sql = "SELECT 'it''s benign', 'super-secret-token' FROM t WHERE tag = $sec$hidden$sec$"
    cleaned = redact_query_text(sql, redact_literals=True)
    assert "super-secret-token" not in cleaned
    assert "hidden" not in cleaned

    uri = "redshift://admin:MyS3cretPass!@cluster.abc.ap-south-1.redshift.amazonaws.com:5439/dev"
    scrubbed_uri = redact_secrets(uri)
    assert "MyS3cretPass!" not in scrubbed_uri
    assert "[REDACTED]" in scrubbed_uri

    bearer = "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig aws_session_token=FwoGZXIv"
    scrubbed_bearer = redact_secrets(bearer)
    assert "eyJhbGciOiJIUzI1NiJ9" not in scrubbed_bearer
    assert "FwoGZXIv" not in scrubbed_bearer


def test_logging_formatters_redact_plaintext_and_nested_extras() -> None:
    record = logging.LogRecord(
        name="redwatch.sec",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg="Failed with password=topsecret",
        args=(),
        exc_info=None,
    )
    record.nested = {"key": "AKIAIOSFODNN7EXAMPLE"}  # type: ignore[attr-defined]

    json_payload = json.loads(JsonFormatter().format(record))
    assert "topsecret" not in json_payload["message"]
    assert "AKIAIOSFODNN7EXAMPLE" not in json.dumps(json_payload)

    plain = RedactingFormatter("%(levelname)s %(message)s").format(record)
    assert "topsecret" not in plain
    assert "[REDACTED]" in plain


def test_s3_exporter_redacts_parquet_metadata_and_blocks_key_traversal() -> None:
    class _FakeS3:
        def __init__(self) -> None:
            self.objects: list[dict[str, Any]] = []

        def put_object(self, **kwargs: Any) -> dict[str, Any]:
            self.objects.append(kwargs)
            return {}

    s3 = _FakeS3()
    exp = S3Exporter(
        config=S3ExporterConfig(enabled=True, bucket="redwatch-hist"),
        region="ap-south-1",
        account_id="123456789012",
        s3_client=s3,
    )
    rec = MetricRecord(
        account_id="123456789012",
        region="ap-south-1",
        cluster_id="prod-rs",
        database="dev",
        collector="query_performance",
        metric_name="query_duration_seconds",
        metric_value=12.0,
        unit=MetricUnit.SECONDS,
        timestamp=datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
        metadata={
            "query_text": (
                "COPY t FROM 's3://b' CREDENTIALS 'aws_access_key_id=AKIAIOSFODNN7EXAMPLE'"
            )
        },
        record_type=RecordType.DETAIL,
    )
    exp.export([rec], metadata={"correlation_id": "c1"})
    table = pq.read_table(io.BytesIO(s3.objects[0]["Body"]))
    meta_json = table.to_pylist()[0]["metadata_json"]
    assert "AKIAIOSFODNN7EXAMPLE" not in meta_json
    assert "[REDACTED]" in meta_json

    with pytest.raises(ExporterError, match="Unsafe S3 key segment"):
        exp.build_object_key(
            account_id="123456789012",
            region="ap-south-1",
            cluster_id="../evil",
            timestamp=datetime(2026, 12, 8, 12, 0, tzinfo=UTC),
            collector="storage",
            correlation_id="c1",
        )


def test_engine_redacts_error_messages_in_summary() -> None:
    class _LeakCollector(BaseCollector):
        name = "storage"

        def validate(self, context: CollectorContext) -> None:
            raise RuntimeError("Auth failed with AKIAIOSFODNN7EXAMPLE password=mysecret")

        def collect(self, context: CollectorContext) -> list[dict[str, Any]]:
            return []

        def transform(
            self, raw_data: list[dict[str, Any]], context: CollectorContext
        ) -> list[MetricRecord]:
            return []

    cfg = build_default_config()
    cfg.exporters.cloudwatch.enabled = False
    c_reg = CollectorRegistry()
    c_reg.register("storage", _LeakCollector)
    engine = MonitoringEngine(
        config=cfg, collector_registry=c_reg, exporter_registry=ExporterRegistry()
    )
    summary = engine.run_once(collectors=["storage"])
    err = summary.collection_results[0].error_message or ""
    assert "AKIAIOSFODNN7EXAMPLE" not in err
    assert "mysecret" not in err


def test_glue_iceberg_rejects_sql_injection_identifiers() -> None:
    with pytest.raises(ValueError):
        GlueIcebergConfig(catalog_name="glue; DROP TABLE x")
    with pytest.raises(ValueError):
        GlueIcebergConfig(warehouse_s3_uri="s3://bucket/path --conf evil=1")
    with pytest.raises(ValueError, match="Invalid SQL identifier"):
        run_iceberg_lifecycle_demo(
            MagicMock(),
            catalog_name="glue_catalog",
            database_name="db; DROP NAMESPACE x",
            table_name="tbl",
        )
    with pytest.raises(ValueError, match="Invalid warehouse S3 URI"):
        build_iceberg_spark_session(
            app_name="job",
            catalog_name="glue_catalog",
            warehouse_path="s3://bucket/path with space",
        )


def test_config_rejects_injection_and_secret_fields() -> None:
    with pytest.raises(ConfigurationError, match="Forbidden secret field"):
        load_config_from_dict(
            {
                "redshift": {
                    "type": "serverless",
                    "workgroup_name": "wg1",
                    "aws_session_token": "tok",
                }
            },
            env={},
        )
    with pytest.raises(ConfigurationError, match="cluster_identifier"):
        load_config_from_dict(
            {
                "redshift": {
                    "type": "provisioned",
                    "cluster_identifier": 'prod" OR 1=1',
                    "db_user": "monitor",
                }
            },
            env={},
        )
    with pytest.raises(ConfigurationError, match="prefix"):
        load_config_from_dict(
            {
                "redshift": {"type": "serverless", "workgroup_name": "wg1"},
                "exporters": {
                    "s3": {"enabled": True, "bucket": "redwatch-hist", "prefix": "../escape"}
                },
            },
            env={},
        )


def test_artifact_bucket_enforces_tls_and_iam_policies_are_scoped() -> None:
    s3_mock = MagicMock()
    s3_mock.head_bucket.side_effect = ClientError(
        {"Error": {"Code": "404", "Message": "Not Found"}}, "HeadBucket"
    )
    sess = MagicMock()
    sess.client.return_value = s3_mock
    ensure_artifact_bucket(sess, "redwatch-art-123", "ap-south-1")
    s3_mock.put_bucket_policy.assert_called_once()
    policy_doc = json.loads(s3_mock.put_bucket_policy.call_args.kwargs["Policy"])
    assert policy_doc["Statement"][0]["Condition"] == {"Bool": {"aws:SecureTransport": "false"}}

    deploy_pol = json.loads(
        (ROOT / "infrastructure/policies/deployment-policy.json").read_text(encoding="utf-8")
    )
    pass_role = next(
        s for s in deploy_pol["Statement"] if s["Sid"] == "IAMPassRoleRestrictedToRedWatchServices"
    )
    assert "iam:PassedToService" in pass_role["Condition"]["StringEquals"]

    runtime_pol = json.loads(
        (ROOT / "infrastructure/policies/runtime-policy.json").read_text(encoding="utf-8")
    )
    creds_stmt = next(
        s for s in runtime_pol["Statement"] if s["Sid"] == "RedshiftIAMTemporaryCredentials"
    )
    assert creds_stmt["Resource"] != "*"
