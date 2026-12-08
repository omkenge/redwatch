"""Shared composition root constructing MonitoringEngine for CLI, Lambda, and Docker."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import boto3

from redwatch.collectors import create_default_collector_registry
from redwatch.config.schema import RedWatchConfig
from redwatch.connectors import BotoCloudWatchMetricsReader, create_redshift_connector
from redwatch.core import MonitoringEngine
from redwatch.exporters import create_default_exporter_registry


def create_boto_session(config: RedWatchConfig) -> boto3.Session:
    """Create a boto3 Session using configured region and optional local profile."""
    kwargs: dict[str, Any] = {"region_name": config.aws.region}
    if config.aws.profile:
        kwargs["profile_name"] = config.aws.profile
    return boto3.Session(**kwargs)


def build_monitoring_engine(
    config: RedWatchConfig,
    *,
    session: boto3.Session | None = None,
    sql_dir: str | Path | None = None,
    redshift_data_client: Any | None = None,
    cloudwatch_client: Any | None = None,
    logs_client: Any | None = None,
    s3_client: Any | None = None,
) -> MonitoringEngine:
    """Construct a fully wired MonitoringEngine using dependency injection."""
    sess = session or create_boto_session(config)
    region = config.aws.region

    rs_data_client = redshift_data_client or sess.client("redshift-data", region_name=region)
    cw_client = cloudwatch_client or sess.client("cloudwatch", region_name=region)
    cw_logs_client = logs_client or sess.client("logs", region_name=region)
    s3_boto_client = s3_client or sess.client("s3", region_name=region)

    connector = create_redshift_connector(
        config.redshift,
        region=region,
        client=rs_data_client,
    )
    cw_reader = BotoCloudWatchMetricsReader(region=region, client=cw_client)

    collector_deps: dict[str, dict[str, Any]] = {
        "storage": {"connector": connector, "sql_dir": sql_dir},
        "query_performance": {"connector": connector, "sql_dir": sql_dir},
        "query_resource": {"connector": connector, "sql_dir": sql_dir},
        "cluster_health": {"cw_reader": cw_reader, "connector": connector, "sql_dir": sql_dir},
        "workload": {"connector": connector, "sql_dir": sql_dir},
        "table_health": {"connector": connector, "sql_dir": sql_dir},
        "kpi": {"connector": connector, "sql_dir": sql_dir},
    }

    exporter_deps: dict[str, dict[str, Any]] = {
        "cloudwatch": {
            "config": config.exporters.cloudwatch,
            "region": region,
            "cw_client": cw_client,
            "logs_client": cw_logs_client,
        },
        "prometheus": {
            "config": config.exporters.prometheus,
        },
    }
    if config.exporters.s3.enabled:
        exporter_deps["s3"] = {
            "config": config.exporters.s3,
            "region": region,
            "account_id": config.aws.account_id,
            "s3_client": s3_boto_client,
        }

    return MonitoringEngine(
        config=config,
        collector_registry=create_default_collector_registry(),
        exporter_registry=create_default_exporter_registry(),
        collector_deps=collector_deps,
        exporter_deps=exporter_deps,
    )
