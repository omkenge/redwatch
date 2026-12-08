"""Unit tests for RedWatch Typer CLI commands, discovery, and deployment helpers."""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from botocore.exceptions import ClientError
from typer.testing import CliRunner

from redwatch.cli import app
from redwatch.cli.deployer import (
    build_cfn_parameters,
    build_lambda_bundle,
    delete_stack,
    deploy_stack,
    ensure_artifact_bucket,
    upload_deployment_assets,
)
from redwatch.cli.discovery import (
    discover_provisioned_clusters,
    discover_serverless_workgroups,
    validate_redshift_connectivity,
)
from redwatch.config import build_default_config
from redwatch.runtime import build_monitoring_engine

runner = CliRunner()


def test_cli_help_and_version() -> None:
    res_help = runner.invoke(app, ["--help"])
    assert res_help.exit_code == 0
    for cmd in ("init", "validate", "deploy", "status", "dashboard", "upgrade", "uninstall", "run"):
        assert cmd in res_help.stdout

    res_ver = runner.invoke(app, ["--version"])
    assert res_ver.exit_code == 0
    assert "RedWatch v" in res_ver.stdout


def test_cli_init_configure_and_dashboard_export(tmp_path: Path) -> None:
    cfg_path = tmp_path / "redwatch.yaml"
    res = runner.invoke(
        app,
        [
            "init",
            "--output",
            str(cfg_path),
            "--region",
            "ap-south-1",
            "--type",
            "serverless",
            "--target-id",
            "analytics-wg",
            "--database",
            "prod",
            "--non-interactive",
        ],
    )
    assert res.exit_code == 0
    assert cfg_path.exists()

    res_cfg = runner.invoke(
        app,
        [
            "configure",
            "--config",
            str(cfg_path),
            "--enable-s3",
            "--s3-bucket",
            "redwatch-hist-123",
            "--namespace",
            "Custom/Redshift",
            "--alert-email",
            "ops@example.com",
        ],
    )
    assert res_cfg.exit_code == 0

    cw_out = tmp_path / "cw.json"
    gf_out = tmp_path / "gf.json"
    res_dash = runner.invoke(
        app,
        [
            "dashboard",
            "--config",
            str(cfg_path),
            "--export-json",
            str(cw_out),
            "--grafana-json",
            str(gf_out),
        ],
    )
    assert res_dash.exit_code == 0
    assert cw_out.exists()
    assert gf_out.exists()
    assert "ap-south-1.console.aws.amazon.com" in res_dash.stdout


def test_cli_dashboard_publish_success_and_error(tmp_path: Path, monkeypatch: Any) -> None:
    cfg_path = tmp_path / "redwatch.yaml"
    runner.invoke(
        app,
        [
            "init",
            "--output",
            str(cfg_path),
            "--region",
            "ap-south-1",
            "--type",
            "provisioned",
            "--target-id",
            "prod-rs",
            "--db-user",
            "monitor",
            "--non-interactive",
        ],
    )
    fake_session = _make_mock_session()
    monkeypatch.setattr("redwatch.cli.commands.create_boto_session", lambda _cfg: fake_session)

    res_pub = runner.invoke(app, ["dashboard", "--config", str(cfg_path), "--publish"])
    assert res_pub.exit_code == 0
    assert "Published CloudWatch dashboard" in res_pub.stdout
    fake_session.client("cloudwatch").put_dashboard.assert_called_once()

    fake_session.client("cloudwatch").put_dashboard.side_effect = ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "Denied"}}, "PutDashboard"
    )
    res_err = runner.invoke(app, ["dashboard", "--config", str(cfg_path), "--publish"])
    assert res_err.exit_code == 1
    assert "publish error" in res_err.stdout


def _make_mock_session() -> MagicMock:
    fake_session = MagicMock()
    fake_sts = MagicMock()
    fake_sts.get_caller_identity.return_value = {
        "Account": "123456789012",
        "Arn": "arn:aws:iam::123456789012:role/redwatch-role",
    }
    fake_iam = MagicMock()
    fake_iam.simulate_principal_policy.return_value = {
        "EvaluationResults": [
            {"EvalActionName": "redshift-data:ExecuteStatement", "EvalDecision": "allowed"}
        ]
    }
    fake_cfn = MagicMock()
    fake_cfn.describe_stacks.return_value = {
        "Stacks": [
            {
                "StackStatus": "CREATE_COMPLETE",
                "Outputs": [{"OutputKey": "DashboardName", "OutputValue": "RedWatch-Redshift-360"}],
            }
        ]
    }
    fake_cfn.update_stack.return_value = {"StackId": "stack-id-1"}
    fake_s3 = MagicMock()
    fake_cw = MagicMock()
    fake_rs = MagicMock()
    fake_rs.describe_clusters.return_value = {"Clusters": [{"ClusterIdentifier": "prod-rs"}]}
    fake_rss = MagicMock()
    fake_rss.list_workgroups.return_value = {"workgroups": [{"workgroupName": "wg-1"}]}

    def _client(name: str, **_kwargs: Any) -> Any:
        mapping = {
            "sts": fake_sts,
            "iam": fake_iam,
            "cloudformation": fake_cfn,
            "s3": fake_s3,
            "cloudwatch": fake_cw,
            "redshift": fake_rs,
            "redshift-serverless": fake_rss,
        }
        return mapping.get(name, MagicMock())

    fake_session.client.side_effect = _client
    return fake_session


def test_cli_validate_deploy_status_upgrade_uninstall(
    tmp_path: Path, monkeypatch: Any
) -> None:
    cfg_path = tmp_path / "redwatch.yaml"
    runner.invoke(
        app,
        [
            "init",
            "--output",
            str(cfg_path),
            "--region",
            "us-east-1",
            "--type",
            "provisioned",
            "--target-id",
            "prod-rs",
            "--db-user",
            "monitor",
            "--non-interactive",
        ],
    )

    fake_session = _make_mock_session()
    monkeypatch.setattr("redwatch.cli.commands.create_boto_session", lambda _cfg: fake_session)

    res_val = runner.invoke(app, ["validate", "--config", str(cfg_path), "--skip-connectivity"])
    assert res_val.exit_code == 0
    assert "PASS" in res_val.stdout

    res_status = runner.invoke(app, ["status", "--config", str(cfg_path)])
    assert res_status.exit_code == 0
    assert "CREATE_COMPLETE" in res_status.stdout

    res_deploy = runner.invoke(
        app, ["deploy", "--config", str(cfg_path), "--no-deps", "--no-wait"]
    )
    assert res_deploy.exit_code == 0
    assert "CREATE_COMPLETE" in res_deploy.stdout

    res_uninstall = runner.invoke(
        app, ["uninstall", "--config", str(cfg_path), "--yes", "--no-wait"]
    )
    assert res_uninstall.exit_code == 0
    assert "Deleted stack" in res_uninstall.stdout


def test_cli_run_once_with_mock_engine(tmp_path: Path, monkeypatch: Any) -> None:
    cfg_path = tmp_path / "redwatch.yaml"
    runner.invoke(
        app,
        [
            "init",
            "--output",
            str(cfg_path),
            "--region",
            "us-east-1",
            "--type",
            "provisioned",
            "--target-id",
            "prod-rs",
            "--db-user",
            "monitor",
            "--non-interactive",
        ],
    )
    fake_engine = MagicMock()
    fake_summary = MagicMock()
    fake_summary.correlation_id = "corr-cli"
    fake_summary.total_records_collected = 5
    fake_summary.total_records_exported = 5
    fake_summary.violations = []
    fake_summary.has_failures = False
    fake_engine.run_once.return_value = fake_summary
    monkeypatch.setattr("redwatch.cli.commands.build_monitoring_engine", lambda _cfg: fake_engine)

    res = runner.invoke(app, ["run", "--config", str(cfg_path), "--collectors", "storage"])
    assert res.exit_code == 0
    assert "corr-cli" in res.stdout


def test_discovery_deployer_and_runtime_helpers(tmp_path: Path) -> None:
    sess = _make_mock_session()
    assert discover_provisioned_clusters(sess, "us-east-1") == ["prod-rs"]
    assert discover_serverless_workgroups(sess, "us-east-1") == ["wg-1"]

    cfg = build_default_config(region="ap-south-1", target_id="prod-rs", db_user="monitor")
    cfg.exporters.s3.enabled = True
    cfg.exporters.s3.bucket = "b1"
    engine = build_monitoring_engine(cfg, session=sess)
    assert engine is not None

    # Test artifact bucket creation when 404
    s3_mock = MagicMock()
    s3_mock.head_bucket.side_effect = ClientError(
        {"Error": {"Code": "404", "Message": "Not Found"}}, "HeadBucket"
    )
    sess_404 = MagicMock()
    sess_404.client.return_value = s3_mock
    assert ensure_artifact_bucket(sess_404, "new-bucket", "ap-south-1") == "new-bucket"
    s3_mock.create_bucket.assert_called_once()

    zip_path = build_lambda_bundle(tmp_path / "collector.zip", include_deps=False)
    assert zip_path.exists()
    with zipfile.ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        assert "handler.py" in names
        assert "sql/storage.sql" in names
        assert "redwatch/core/engine.py" in names

    uploaded = upload_deployment_assets(
        sess, bucket_name="b1", prefix="redwatch-aws", region="ap-south-1", lambda_zip=zip_path
    )
    assert "main.yaml" in uploaded
    assert "lambda/collector.zip" in uploaded

    params = {
        p["ParameterKey"]: p["ParameterValue"]
        for p in build_cfn_parameters(cfg, templates_bucket="b1")
    }
    assert params["ClusterIdentifier"] == "prod-rs"
    assert params["TemplatesBucketName"] == "b1"

    assert deploy_stack(sess, cfg, templates_bucket="b1", wait=False)["stack_name"] == (
        "redwatch-production"
    )
    assert delete_stack(sess, cfg, wait=False) == "redwatch-production"

    # Connectivity validation check failure branch
    bad_sess = MagicMock()
    bad_data = MagicMock()
    bad_data.execute_statement.side_effect = ClientError(
        {"Error": {"Code": "AccessDeniedException", "Message": "Denied"}}, "ExecuteStatement"
    )
    bad_sess.client.return_value = bad_data
    conn_chk = validate_redshift_connectivity(cfg, bad_sess)
    assert conn_chk.passed is False
