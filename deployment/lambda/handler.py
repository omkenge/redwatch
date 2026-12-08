"""Thin AWS Lambda entrypoint delegating to RedWatch MonitoringEngine."""

from __future__ import annotations

import os
from typing import Any

import boto3

from redwatch.config import load_config
from redwatch.runtime import build_monitoring_engine
from redwatch.utils.logging import configure_logging, get_logger, set_correlation_id

logger = get_logger("lambda.handler")


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """AWS Lambda entrypoint triggered by EventBridge Scheduler or manual invocation."""
    request_id = getattr(context, "aws_request_id", None)
    cid = set_correlation_id(request_id)

    config_path = os.environ.get("REDWATCH_CONFIG_PATH")
    config = load_config(config_path)
    configure_logging(config.runtime.log_level, json_format=config.runtime.json_logs)

    if not config.aws.account_id and context is not None:
        arn = getattr(context, "invoked_function_arn", "")
        parts = arn.split(":")
        if len(parts) >= 5 and parts[4].isdigit():
            config = config.model_copy(
                update={"aws": config.aws.model_copy(update={"account_id": parts[4]})}
            )

    if not config.aws.account_id:
        try:
            acct = boto3.client("sts", region_name=config.aws.region).get_caller_identity()[
                "Account"
            ]
            config = config.model_copy(
                update={"aws": config.aws.model_copy(update={"account_id": acct})}
            )
        except Exception:  # noqa: BLE001
            logger.debug("Unable to resolve AWS account ID via STS")

    requested_collectors: list[str] | None = None
    if isinstance(event, dict) and event.get("collectors"):
        raw = event["collectors"]
        if isinstance(raw, list):
            requested_collectors = [str(c) for c in raw]
        elif isinstance(raw, str):
            requested_collectors = [c.strip() for c in raw.split(",") if c.strip()]

    engine = build_monitoring_engine(config)
    summary = engine.run_once(
        collectors=requested_collectors,
        force=True,
        correlation_id=cid,
    )

    return {
        "statusCode": 207 if summary.has_failures else 200,
        "correlation_id": summary.correlation_id,
        "cluster_id": summary.cluster_id,
        "total_records_collected": summary.total_records_collected,
        "total_records_exported": summary.total_records_exported,
        "has_failures": summary.has_failures,
        "collectors": [
            {
                "collector": r.collector,
                "status": r.status.value,
                "records": len(r.records),
                "error_code": r.error_code,
            }
            for r in summary.collection_results
        ],
        "exporters": [
            {
                "exporter": e.exporter,
                "success": e.success,
                "exported_count": e.exported_count,
                "error_message": e.error_message,
            }
            for e in summary.export_results
        ],
        "violations_count": len(summary.violations),
    }
