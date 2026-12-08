"""Unit tests for Lambda handler and optional Glue/Iceberg integration."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from redwatch.integrations.glue import GlueIcebergConfig
from redwatch.integrations.iceberg import parse_snapshot_row


def test_glue_iceberg_config_and_snapshot_parser() -> None:
    cfg = GlueIcebergConfig(
        catalog_name="glue_catalog",
        database_name="analytics_iceberg",
        table_name="metrics",
        warehouse_s3_uri="s3://my-lakehouse/warehouse/",
    )
    spark_conf = cfg.build_spark_conf()
    assert (
        spark_conf["spark.sql.extensions"]
        == "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions"
    )
    assert (
        spark_conf["spark.sql.catalog.glue_catalog.catalog-impl"]
        == "org.apache.iceberg.aws.glue.GlueCatalog"
    )
    glue_args = cfg.build_glue_job_arguments()
    assert glue_args["--datalake-formats"] == "iceberg"

    snap = parse_snapshot_row(
        "glue_catalog.analytics_iceberg.metrics",
        {
            "snapshot_id": 123456789,
            "operation": "append",
            "summary": {"added-records": "50", "total-records": "150", "total-data-files": "3"},
        },
    )
    assert snap.snapshot_id == 123456789
    assert snap.added_records == 50
    assert snap.total_records == 150


def test_lambda_handler_invokes_monitoring_engine(monkeypatch: Any) -> None:
    handler_path = Path(__file__).resolve().parents[2] / "deployment" / "lambda" / "handler.py"
    spec = importlib.util.spec_from_file_location("redwatch_lambda_handler", handler_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["redwatch_lambda_handler"] = module
    spec.loader.exec_module(module)

    monkeypatch.setenv("REDWATCH_REDSHIFT_TYPE", "serverless")
    monkeypatch.setenv("REDWATCH_REDSHIFT_WORKGROUP", "wg-lambda")
    monkeypatch.setenv("REDWATCH_REDSHIFT_DATABASE", "dev")
    monkeypatch.setenv("REDWATCH_AWS_REGION", "us-east-1")

    fake_engine = MagicMock()
    fake_summary = MagicMock()
    fake_summary.correlation_id = "req-1"
    fake_summary.cluster_id = "wg-lambda"
    fake_summary.total_records_collected = 10
    fake_summary.total_records_exported = 10
    fake_summary.has_failures = False
    fake_summary.collection_results = []
    fake_summary.export_results = []
    fake_summary.violations = []
    fake_engine.run_once.return_value = fake_summary

    monkeypatch.setattr(module, "build_monitoring_engine", lambda _cfg: fake_engine)

    ctx = MagicMock()
    ctx.aws_request_id = "req-1"
    ctx.invoked_function_arn = "arn:aws:lambda:us-east-1:123456789012:function:redwatch"

    response = module.lambda_handler({"collectors": ["storage", "workload"]}, ctx)
    assert response["statusCode"] == 200
    assert response["cluster_id"] == "wg-lambda"
    fake_engine.run_once.assert_called_once()
