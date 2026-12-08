"""Unit tests for RedWatch configuration loading, validation, overrides, and migration."""

from __future__ import annotations

from pathlib import Path

import pytest

from redwatch.config import (
    CURRENT_CONFIG_VERSION,
    build_default_config,
    dump_config_yaml,
    load_config,
    load_config_from_dict,
)
from redwatch.core.models import AuthMode, RedshiftDeploymentType
from redwatch.utils.errors import ConfigurationError


def test_default_config_round_trip(tmp_path: Path) -> None:
    cfg = build_default_config(region="ap-south-1", target_id="prod-rs", db_user="monitor")
    yaml_text = dump_config_yaml(cfg)
    cfg_file = tmp_path / "redwatch.yaml"
    cfg_file.write_text(yaml_text, encoding="utf-8")

    loaded = load_config(cfg_file, env={})
    assert loaded.version == CURRENT_CONFIG_VERSION
    assert loaded.aws.region == "ap-south-1"
    assert loaded.redshift.cluster_identifier == "prod-rs"
    assert loaded.redshift.type == RedshiftDeploymentType.PROVISIONED


def test_serverless_config_validation() -> None:
    cfg = load_config_from_dict(
        {
            "aws": {"region": "us-west-2"},
            "redshift": {
                "type": "serverless",
                "workgroup_name": "analytics-wg",
                "database": "dev",
                "authentication": "iam",
            },
        },
        env={},
    )
    assert cfg.redshift.type == RedshiftDeploymentType.SERVERLESS
    assert cfg.redshift.target_id == "analytics-wg"


def test_rejects_raw_credentials_in_yaml() -> None:
    with pytest.raises(ConfigurationError, match="Forbidden secret field"):
        load_config_from_dict(
            {
                "redshift": {
                    "type": "provisioned",
                    "cluster_identifier": "c1",
                    "db_user": "u1",
                    "password": "plaintext-secret",
                }
            },
            env={},
        )


def test_missing_cluster_id_raises_clear_error() -> None:
    with pytest.raises(ConfigurationError, match="cluster_identifier"):
        load_config_from_dict(
            {
                "redshift": {
                    "type": "provisioned",
                    "database": "dev",
                    "db_user": "u1",
                }
            },
            env={},
        )


def test_secrets_manager_requires_secret_arn() -> None:
    with pytest.raises(ConfigurationError, match="secret_arn"):
        load_config_from_dict(
            {
                "redshift": {
                    "type": "serverless",
                    "workgroup_name": "wg1",
                    "authentication": AuthMode.SECRETS_MANAGER.value,
                }
            },
            env={},
        )


def test_env_overrides_and_collector_filter() -> None:
    cfg = load_config_from_dict(
        {
            "aws": {"region": "us-east-1"},
            "redshift": {
                "type": "provisioned",
                "cluster_identifier": "orig",
                "db_user": "u1",
            },
        },
        env={
            "REDWATCH_AWS_REGION": "eu-west-1",
            "REDWATCH_REDSHIFT_CLUSTER_ID": "overridden-cluster",
            "REDWATCH_S3_ENABLED": "true",
            "REDWATCH_S3_BUCKET": "my-redwatch-bucket",
            "REDWATCH_ENABLED_COLLECTORS": "storage,workload",
        },
    )
    assert cfg.aws.region == "eu-west-1"
    assert cfg.redshift.cluster_identifier == "overridden-cluster"
    assert cfg.exporters.s3.enabled is True
    assert cfg.exporters.s3.bucket == "my-redwatch-bucket"
    assert cfg.collectors.enabled_names() == ["storage", "workload"]


def test_legacy_config_migration() -> None:
    cfg = load_config_from_dict(
        {
            "version": "0.9",
            "redshift": {
                "type": "provisioned",
                "cluster_id": "legacy-cluster",
                "auth_mode": "iam",
                "db_user": "monitor",
            },
        },
        env={},
    )
    assert cfg.version == CURRENT_CONFIG_VERSION
    assert cfg.redshift.cluster_identifier == "legacy-cluster"
