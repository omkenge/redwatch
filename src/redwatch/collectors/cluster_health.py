"""ClusterHealthCollector: collects CPU, storage, connections, and cluster health."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from redwatch.connectors.capabilities import get_capability
from redwatch.connectors.sql_loader import load_sql
from redwatch.core.interfaces import (
    BaseCollector,
    CloudWatchMetricsReader,
    CollectorContext,
    RedshiftConnector,
)
from redwatch.core.models import MetricRecord, MetricUnit, RecordType
from redwatch.types import RedshiftDeploymentType
from redwatch.utils.errors import CollectorError
from redwatch.utils.logging import get_logger

logger = get_logger("collectors.cluster_health")

_PROVISIONED_CW_SPECS: tuple[tuple[str, str, MetricUnit], ...] = (
    ("CPUUtilization", "cpu_utilization_pct", MetricUnit.PERCENT),
    ("PercentageDiskSpaceUsed", "storage_utilization_pct", MetricUnit.PERCENT),
    ("DatabaseConnections", "database_connections", MetricUnit.COUNT),
    ("HealthStatus", "cluster_health_status", MetricUnit.COUNT),
)

_SERVERLESS_CW_SPECS: tuple[tuple[str, str, MetricUnit], ...] = (
    ("ComputeCapacity", "compute_capacity_rpus", MetricUnit.COUNT),
    ("DatabaseConnections", "database_connections", MetricUnit.COUNT),
    ("QueriesRunning", "serverless_queries_running", MetricUnit.COUNT),
    ("QueriesQueued", "serverless_queries_queued", MetricUnit.COUNT),
)


class ClusterHealthCollector(BaseCollector):
    """Collects AWS-vended CloudWatch cluster/workgroup metrics and optional SQL session probe."""

    name = "cluster_health"
    version = "1.0.0"
    required_permissions = (
        "cloudwatch:GetMetricStatistics",
        "redshift-data:ExecuteStatement",
        "redshift-data:DescribeStatement",
        "redshift-data:GetStatementResult",
    )

    def __init__(
        self,
        *,
        cw_reader: CloudWatchMetricsReader | None = None,
        connector: RedshiftConnector | None = None,
        sql_dir: str | Path | None = None,
    ) -> None:
        self._cw_reader = cw_reader
        self._connector = connector
        self._sql_dir = sql_dir

    def validate(self, context: CollectorContext) -> None:
        if self._cw_reader is None and self._connector is None:
            raise CollectorError(
                "ClusterHealthCollector requires at least a CloudWatchMetricsReader "
                "or RedshiftConnector"
            )

    def collect(self, context: CollectorContext) -> list[dict[str, Any]]:
        lookback = int(context.settings.get("lookback_minutes", 15))
        observations: list[dict[str, Any]] = []

        if self._cw_reader is not None:
            if context.deployment_type == RedshiftDeploymentType.PROVISIONED:
                namespace = "AWS/Redshift"
                dimensions = [{"Name": "ClusterIdentifier", "Value": context.cluster_id}]
                specs = _PROVISIONED_CW_SPECS
            else:
                namespace = "AWS/Redshift-Serverless"
                dimensions = [{"Name": "Workgroup", "Value": context.cluster_id}]
                specs = _SERVERLESS_CW_SPECS

            for cw_metric, canonical_name, unit in specs:
                datapoints = self._cw_reader.get_metric_statistics(
                    namespace=namespace,
                    metric_name=cw_metric,
                    dimensions=dimensions,
                    period_seconds=300,
                    lookback_minutes=lookback,
                    statistic="Average",
                )
                if datapoints:
                    latest = datapoints[-1]
                    observations.append(
                        {
                            "source": "cloudwatch",
                            "cw_namespace": namespace,
                            "cw_metric": cw_metric,
                            "metric_name": canonical_name,
                            "value": float(latest.get("Average", 0.0)),
                            "unit": unit,
                            "timestamp": latest.get("Timestamp", datetime.now(UTC)),
                        }
                    )

        if self._connector is not None:
            cap = get_capability(self.name, context.deployment_type)
            if cap and cap.sql_file:
                try:
                    sql = load_sql(cap.sql_file, sql_dir=self._sql_dir)
                    res = self._connector.run_query(sql, statement_name="redwatch-cluster-probe")
                    if res.rows:
                        observations.append(
                            {
                                "source": "redshift_sql",
                                "metric_name": "active_sessions",
                                "value": float(res.rows[0].get("active_sessions") or 0.0),
                                "unit": MetricUnit.COUNT,
                                "timestamp": datetime.now(UTC),
                            }
                        )
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "Cluster health SQL probe failed; keeping CloudWatch observations",
                        extra={"error": str(exc)},
                    )

        return observations

    def transform(
        self,
        raw_data: list[dict[str, Any]],
        context: CollectorContext,
    ) -> list[MetricRecord]:
        dims = {
            "ClusterId": context.cluster_id,
            "Environment": context.environment,
            "Database": context.database,
            "Collector": self.name,
        }
        records: list[MetricRecord] = []
        for obs in raw_data:
            unit = obs["unit"]
            if not isinstance(unit, MetricUnit):
                unit = MetricUnit(str(unit))
            records.append(
                MetricRecord(
                    deployment_type=context.deployment_type,
                    account_id=context.account_id,
                    region=context.region,
                    cluster_id=context.cluster_id,
                    database=context.database,
                    collector=self.name,
                    metric_name=str(obs["metric_name"]),
                    metric_value=round(float(obs["value"]), 4),
                    unit=unit,
                    timestamp=obs.get("timestamp") or datetime.now(UTC),
                    dimensions=dims,
                    metadata={"source": obs.get("source", "unknown")},
                    record_type=RecordType.METRIC,
                )
            )
        return records
