"""Configuration loading, environment variable overrides, and schema migration."""

from __future__ import annotations

import os
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from redwatch.config.schema import CURRENT_CONFIG_VERSION, RedWatchConfig
from redwatch.utils.errors import ConfigurationError

_FORBIDDEN_SECRET_KEYS = frozenset(
    {
        "password",
        "db_password",
        "passphrase",
        "aws_secret_access_key",
        "aws_access_key_id",
        "aws_session_token",
        "secret_access_key",
        "access_key_id",
        "session_token",
        "private_key",
        "api_key",
        "client_secret",
    }
)


def _parse_bool(raw: str) -> bool:
    val = raw.strip().lower()
    if val in {"1", "true", "yes", "on"}:
        return True
    if val in {"0", "false", "no", "off"}:
        return False
    raise ConfigurationError(f"Invalid boolean override value: {raw!r}")


def _set_nested(data: dict[str, Any], path: tuple[str, ...], value: Any) -> None:
    cur = data
    for key in path[:-1]:
        node = cur.get(key)
        if not isinstance(node, dict):
            node = {}
            cur[key] = node
        cur = node
    cur[path[-1]] = value


def _reject_raw_credentials(data: Mapping[str, Any], prefix: str = "") -> None:
    for key, val in data.items():
        full_key = f"{prefix}.{key}" if prefix else str(key)
        if str(key).lower() in _FORBIDDEN_SECRET_KEYS:
            raise ConfigurationError(
                f"Forbidden secret field '{full_key}' detected in configuration. "
                "Never store passwords or AWS access keys in YAML config; "
                "use IAM or Secrets Manager."
            )
        if isinstance(val, Mapping):
            _reject_raw_credentials(val, full_key)


def migrate_config_dict(raw: dict[str, Any]) -> dict[str, Any]:
    """Migrate older RedWatch configuration formats to CURRENT_CONFIG_VERSION."""
    migrated = deepcopy(raw)
    version = str(migrated.get("version", "0.9"))

    if version == CURRENT_CONFIG_VERSION:
        return migrated

    if version in {"0.9", "0.1", "0.2", "0.3"}:
        migrated["version"] = CURRENT_CONFIG_VERSION
        # Migrate legacy flat keys if present
        redshift = migrated.setdefault("redshift", {})
        if isinstance(redshift, dict):
            if "cluster_id" in redshift and "cluster_identifier" not in redshift:
                redshift["cluster_identifier"] = redshift.pop("cluster_id")
            if "auth_mode" in redshift and "authentication" not in redshift:
                redshift["authentication"] = redshift.pop("auth_mode")
        return migrated

    raise ConfigurationError(
        f"Unsupported configuration version '{version}'. Supported: 0.9, {CURRENT_CONFIG_VERSION}"
    )


_ENV_MAP: dict[str, tuple[tuple[str, ...], str]] = {
    "REDWATCH_ENVIRONMENT": (("project", "environment"), "str"),
    "REDWATCH_AWS_REGION": (("aws", "region"), "str"),
    "AWS_REGION": (("aws", "region"), "str"),
    "AWS_DEFAULT_REGION": (("aws", "region"), "str"),
    "REDWATCH_AWS_PROFILE": (("aws", "profile"), "str"),
    "REDWATCH_AWS_ACCOUNT_ID": (("aws", "account_id"), "str"),
    "REDWATCH_REDSHIFT_TYPE": (("redshift", "type"), "str"),
    "REDWATCH_REDSHIFT_CLUSTER_ID": (("redshift", "cluster_identifier"), "str"),
    "REDWATCH_REDSHIFT_WORKGROUP": (("redshift", "workgroup_name"), "str"),
    "REDWATCH_REDSHIFT_DATABASE": (("redshift", "database"), "str"),
    "REDWATCH_REDSHIFT_AUTH": (("redshift", "authentication"), "str"),
    "REDWATCH_REDSHIFT_DB_USER": (("redshift", "db_user"), "str"),
    "REDWATCH_REDSHIFT_SECRET_ARN": (("redshift", "secret_arn"), "str"),
    "REDWATCH_CW_ENABLED": (("exporters", "cloudwatch", "enabled"), "bool"),
    "REDWATCH_CW_NAMESPACE": (("exporters", "cloudwatch", "namespace"), "str"),
    "REDWATCH_CW_LOG_GROUP": (("exporters", "cloudwatch", "log_group_name"), "str"),
    "REDWATCH_S3_ENABLED": (("exporters", "s3", "enabled"), "bool"),
    "REDWATCH_S3_BUCKET": (("exporters", "s3", "bucket"), "str"),
    "REDWATCH_S3_PREFIX": (("exporters", "s3", "prefix"), "str"),
    "REDWATCH_PROMETHEUS_ENABLED": (("exporters", "prometheus", "enabled"), "bool"),
    "REDWATCH_PROMETHEUS_PORT": (("exporters", "prometheus", "port"), "int"),
    "REDWATCH_PROMETHEUS_BIND_ADDRESS": (("exporters", "prometheus", "bind_address"), "str"),
    "REDWATCH_LOG_LEVEL": (("runtime", "log_level"), "str"),
    "REDWATCH_KPI_SLA_SECONDS": (("collectors", "kpi", "sla_seconds"), "float"),
    "REDWATCH_KPI_COST_PER_TB_USD": (("collectors", "kpi", "cost_per_tb_scanned_usd"), "float"),
}


def apply_env_overrides(
    data: dict[str, Any],
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Apply REDWATCH_* environment variable overrides on top of parsed config."""
    source = env if env is not None else os.environ
    updated = deepcopy(data)

    # AWS_REGION / AWS_DEFAULT_REGION act as fallbacks when aws.region isn't explicitly set,
    # whereas REDWATCH_AWS_REGION always overrides.
    for env_key, (path, kind) in _ENV_MAP.items():
        if env_key not in source or not source[env_key].strip():
            continue
        if env_key in {"AWS_REGION", "AWS_DEFAULT_REGION"}:
            existing_region = updated.get("aws", {}).get("region")
            if existing_region and "REDWATCH_AWS_REGION" not in source:
                continue
        raw_val = source[env_key].strip()
        parsed: Any
        if kind == "bool":
            parsed = _parse_bool(raw_val)
        elif kind == "int":
            try:
                parsed = int(raw_val)
            except ValueError as exc:
                raise ConfigurationError(f"Invalid integer for {env_key}: {raw_val!r}") from exc
        elif kind == "float":
            try:
                parsed = float(raw_val)
            except ValueError as exc:
                raise ConfigurationError(f"Invalid float for {env_key}: {raw_val!r}") from exc
        else:
            parsed = raw_val
        _set_nested(updated, path, parsed)

    # Allow enabling/disabling specific collectors via REDWATCH_ENABLED_COLLECTORS=storage,workload
    if "REDWATCH_ENABLED_COLLECTORS" in source and source["REDWATCH_ENABLED_COLLECTORS"].strip():
        enabled = {
            item.strip().lower()
            for item in source["REDWATCH_ENABLED_COLLECTORS"].split(",")
            if item.strip()
        }
        collectors = updated.setdefault("collectors", {})
        for cname in (
            "storage",
            "query_performance",
            "query_resource",
            "cluster_health",
            "workload",
            "table_health",
            "kpi",
        ):
            node = collectors.setdefault(cname, {})
            if isinstance(node, dict):
                node["enabled"] = cname in enabled

    # Allow selecting any built-in KPIs via REDWATCH_ENABLED_KPIS=query_sla_compliance_pct,...
    if "REDWATCH_ENABLED_KPIS" in source and source["REDWATCH_ENABLED_KPIS"].strip():
        selected_kpis = [
            item.strip()
            for item in source["REDWATCH_ENABLED_KPIS"].split(",")
            if item.strip()
        ]
        collectors = updated.setdefault("collectors", {})
        kpi_node = collectors.setdefault("kpi", {})
        if isinstance(kpi_node, dict):
            kpi_node["enabled_kpis"] = selected_kpis

    return updated


def load_config_from_dict(
    raw: dict[str, Any],
    *,
    env: Mapping[str, str] | None = None,
) -> RedWatchConfig:
    """Validate and construct RedWatchConfig from a dictionary."""
    _reject_raw_credentials(raw)
    migrated = migrate_config_dict(raw)
    merged = apply_env_overrides(migrated, env=env)
    try:
        return RedWatchConfig.model_validate(merged)
    except ValidationError as exc:
        errors = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        raise ConfigurationError(f"Configuration validation failed: {errors}") from exc


def load_config(
    path: str | Path | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> RedWatchConfig:
    """Load RedWatchConfig from a YAML file (or purely from env vars if path is None)."""
    raw: dict[str, Any] = {}
    if path is not None:
        cfg_path = Path(path)
        if not cfg_path.exists():
            raise ConfigurationError(f"Configuration file not found: {cfg_path}")
        try:
            loaded = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ConfigurationError(f"Invalid YAML in {cfg_path}: {exc}") from exc
        if loaded is None:
            loaded = {}
        if not isinstance(loaded, dict):
            raise ConfigurationError(f"Configuration file {cfg_path} must contain a YAML mapping")
        raw = loaded
    return load_config_from_dict(raw, env=env)


def dump_config_yaml(config: RedWatchConfig) -> str:
    """Serialize RedWatchConfig cleanly to YAML."""
    payload = config.model_dump(mode="json", exclude_none=True)
    return yaml.safe_dump(payload, sort_keys=False, default_flow_style=False)
