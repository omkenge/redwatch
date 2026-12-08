"""CloudWatch Alarm specification builder for RedWatch."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from redwatch.config.schema import RedWatchConfig
from redwatch.types import RedshiftDeploymentType


@dataclass(frozen=True)
class AlarmSpec:
    """CloudWatch Alarm definition generated from RedWatchConfig."""

    alarm_name: str
    description: str
    namespace: str
    metric_name: str
    statistic: str
    period: int
    evaluation_periods: int
    threshold: float
    comparison_operator: str
    dimensions: list[dict[str, str]]
    treat_missing_data: str = "notBreaching"

    def to_put_metric_alarm_kwargs(self, sns_topic_arn: str | None = None) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "AlarmName": self.alarm_name,
            "AlarmDescription": self.description,
            "Namespace": self.namespace,
            "MetricName": self.metric_name,
            "Statistic": self.statistic,
            "Period": self.period,
            "EvaluationPeriods": self.evaluation_periods,
            "Threshold": self.threshold,
            "ComparisonOperator": self.comparison_operator,
            "Dimensions": self.dimensions,
            "TreatMissingData": self.treat_missing_data,
        }
        if sns_topic_arn:
            kwargs["AlarmActions"] = [sns_topic_arn]
            kwargs["OKActions"] = [sns_topic_arn]
        return kwargs


def build_alarm_specs(config: RedWatchConfig) -> list[AlarmSpec]:
    """Generate configurable CloudWatch Alarm specs from RedWatchConfig."""
    if not config.alerts.enabled:
        return []

    ns = config.exporters.cloudwatch.namespace
    cluster_id = config.redshift.target_id
    env = config.project.environment
    db = config.redshift.database
    prefix = f"{config.project.name}-{env}-{cluster_id}"

    def _dims(collector: str) -> list[dict[str, str]]:
        return [
            {"Name": "ClusterId", "Value": cluster_id},
            {"Name": "Environment", "Value": env},
            {"Name": "Database", "Value": db},
            {"Name": "Collector", "Value": collector},
        ]

    specs: list[AlarmSpec] = []
    if (
        config.collectors.cluster_health.enabled
        and config.redshift.type == RedshiftDeploymentType.PROVISIONED
    ):
        specs.append(
            AlarmSpec(
                alarm_name=f"{prefix}-high-cpu",
                description="Redshift CPU utilization above configured threshold",
                namespace=ns,
                metric_name="cpu_utilization_pct",
                statistic="Average",
                period=300,
                evaluation_periods=2,
                threshold=config.alerts.cpu_threshold,
                comparison_operator="GreaterThanThreshold",
                dimensions=_dims("cluster_health"),
            )
        )
        specs.append(
            AlarmSpec(
                alarm_name=f"{prefix}-high-storage",
                description="Redshift storage utilization above configured threshold",
                namespace=ns,
                metric_name="storage_utilization_pct",
                statistic="Average",
                period=300,
                evaluation_periods=2,
                threshold=config.alerts.storage_threshold,
                comparison_operator="GreaterThanThreshold",
                dimensions=_dims("cluster_health"),
            )
        )

    if config.collectors.query_performance.enabled:
        specs.append(
            AlarmSpec(
                alarm_name=f"{prefix}-slow-queries",
                description="Redshift max query execution duration above threshold",
                namespace=ns,
                metric_name="query_duration_seconds_max",
                statistic="Maximum",
                period=900,
                evaluation_periods=1,
                threshold=config.alerts.query_duration_seconds,
                comparison_operator="GreaterThanThreshold",
                dimensions=_dims("query_performance"),
            )
        )

    if config.collectors.workload.enabled:
        specs.append(
            AlarmSpec(
                alarm_name=f"{prefix}-failed-queries",
                description="Redshift failed queries count above threshold",
                namespace=ns,
                metric_name="failed_queries_count",
                statistic="Sum",
                period=300,
                evaluation_periods=1,
                threshold=float(config.alerts.failed_queries_threshold),
                comparison_operator="GreaterThanOrEqualToThreshold",
                dimensions=_dims("workload"),
            )
        )

    if config.collectors.query_resource.enabled:
        specs.append(
            AlarmSpec(
                alarm_name=f"{prefix}-high-disk-spill",
                description="Redshift total query disk spill MB above threshold",
                namespace=ns,
                metric_name="total_disk_spill_mb",
                statistic="Maximum",
                period=900,
                evaluation_periods=1,
                threshold=config.alerts.disk_spill_mb_threshold,
                comparison_operator="GreaterThanThreshold",
                dimensions=_dims("query_resource"),
            )
        )

    if config.collectors.storage.enabled:
        specs.append(
            AlarmSpec(
                alarm_name=f"{prefix}-rapid-storage-growth",
                description="Redshift storage growth rate above threshold",
                namespace=ns,
                metric_name="storage_growth_pct",
                statistic="Maximum",
                period=3600,
                evaluation_periods=1,
                threshold=config.alerts.storage_growth_pct_threshold,
                comparison_operator="GreaterThanThreshold",
                dimensions=_dims("storage"),
            )
        )

    # Collector health & missing-data alarm
    enabled = config.collectors.enabled_names()
    if enabled:
        specs.append(
            AlarmSpec(
                alarm_name=f"{prefix}-collector-health",
                description="RedWatch collector failure or missing monitoring telemetry",
                namespace=ns,
                metric_name="collector_health",
                statistic="Minimum",
                period=900,
                evaluation_periods=2,
                threshold=1.0,
                comparison_operator="LessThanThreshold",
                dimensions=_dims(enabled[0]),
                treat_missing_data="breaching",
            )
        )

    return specs
