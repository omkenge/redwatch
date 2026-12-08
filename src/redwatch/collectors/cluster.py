"""Cluster observability collector using AWS CloudWatch and Redshift APIs."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError

from redwatch.config import DeploymentType, RedwatchConfig
from redwatch.core.base import BaseCollector
from redwatch.core.connection import RedshiftConnection
from redwatch.core.models import CloudWatchMetricSeries, ClusterInfo, ClusterMetrics
from redwatch.exceptions import ConnectionError, UnsupportedCapabilityError
from redwatch.redaction import mask_secrets

_PROVISIONED_CW_METRICS: tuple[tuple[str, str, str], ...] = (
    ("CPUUtilization", "cpu_utilization_pct", "Average"),
    ("DatabaseConnections", "database_connections", "Average"),
    ("PercentageDiskSpaceUsed", "percentage_disk_space_used", "Average"),
    ("ReadIOPS", "read_iops", "Average"),
    ("WriteIOPS", "write_iops", "Average"),
    ("ReadThroughput", "read_throughput_bps", "Average"),
    ("WriteThroughput", "write_throughput_bps", "Average"),
    ("NetworkReceiveThroughput", "network_receive_bps", "Average"),
    ("NetworkTransmitThroughput", "network_transmit_bps", "Average"),
    ("HealthStatus", "health_status", "Minimum"),
)

_SERVERLESS_CW_METRICS: tuple[tuple[str, str, str], ...] = (
    ("ComputeCapacity", "compute_capacity_rpus", "Average"),
    ("DatabaseConnections", "database_connections", "Average"),
    ("QueriesRunning", "queries_running", "Average"),
    ("QueriesQueued", "queries_queued", "Average"),
)


class ClusterCollector(BaseCollector):
    """Collects Redshift cluster metadata and CloudWatch infrastructure metrics."""

    name = "cluster"

    def __init__(self, connection: RedshiftConnection, config: RedwatchConfig) -> None:
        self._conn = connection
        self._config = config

    def _target_id(self) -> str:
        if self._config.deployment_type == DeploymentType.PROVISIONED:
            return self._config.cluster_identifier or self._config.host or "unknown"
        return self._config.workgroup_name or self._config.host or "unknown"

    def get_cluster_info(self) -> ClusterInfo:
        """Fetch cluster or serverless workgroup metadata via AWS Redshift APIs."""
        target_id = self._target_id()
        cache_key = f"cluster_info:{self._config.deployment_type.value}:{target_id}"
        cached = self._conn.cache_get(cache_key)
        if isinstance(cached, ClusterInfo):
            return cached

        try:
            if self._config.deployment_type == DeploymentType.PROVISIONED:
                if not self._config.cluster_identifier:
                    info = ClusterInfo(
                        target_id=target_id,
                        deployment_type=self._config.deployment_type,
                        region=self._config.region,
                        database=self._config.database,
                        endpoint_address=self._config.host,
                        endpoint_port=self._config.port,
                    )
                else:
                    resp = self._conn.redshift_client.describe_clusters(
                        ClusterIdentifier=self._config.cluster_identifier
                    )
                    clusters = resp.get("Clusters", [])
                    c = clusters[0] if clusters else {}
                    ep = c.get("Endpoint") or {}
                    info = ClusterInfo(
                        target_id=str(c.get("ClusterIdentifier") or target_id),
                        deployment_type=DeploymentType.PROVISIONED,
                        region=self._config.region,
                        database=self._config.database,
                        status=str(c.get("ClusterStatus") or "unknown"),
                        node_type=c.get("NodeType"),
                        number_of_nodes=c.get("NumberOfNodes"),
                        endpoint_address=ep.get("Address") or self._config.host,
                        endpoint_port=ep.get("Port") or self._config.port,
                        encrypted=c.get("Encrypted"),
                        publicly_accessible=c.get("PubliclyAccessible"),
                        cluster_version=c.get("ClusterVersion"),
                    )
            else:
                if not self._config.workgroup_name:
                    info = ClusterInfo(
                        target_id=target_id,
                        deployment_type=DeploymentType.SERVERLESS,
                        region=self._config.region,
                        database=self._config.database,
                        endpoint_address=self._config.host,
                        endpoint_port=self._config.port,
                    )
                else:
                    resp = self._conn.serverless_client.get_workgroup(
                        workgroupName=self._config.workgroup_name
                    )
                    wg = resp.get("workgroup", {})
                    ep = wg.get("endpoint") or {}
                    info = ClusterInfo(
                        target_id=str(wg.get("workgroupName") or target_id),
                        deployment_type=DeploymentType.SERVERLESS,
                        region=self._config.region,
                        database=self._config.database,
                        status=str(wg.get("status") or "unknown"),
                        endpoint_address=ep.get("address") or self._config.host,
                        endpoint_port=ep.get("port") or self._config.port,
                        base_capacity_rpus=wg.get("baseCapacity"),
                        max_capacity_rpus=wg.get("maxCapacity"),
                        publicly_accessible=wg.get("publiclyAccessible"),
                    )
            self._conn.cache_set(cache_key, info)
            return info
        except (ClientError, BotoCoreError) as exc:
            raise ConnectionError(
                f"Failed describing Redshift target '{target_id}': {mask_secrets(str(exc))}"
            ) from exc

    def _fetch_cw_series(
        self,
        *,
        namespace: str,
        metric_name: str,
        dimensions: list[dict[str, str]],
        hours: int,
        period: int,
        stat: str,
    ) -> CloudWatchMetricSeries:
        end = datetime.now(timezone.utc)
        start = end - timedelta(hours=max(1, hours))
        resp = self._conn.cloudwatch_client.get_metric_statistics(
            Namespace=namespace,
            MetricName=metric_name,
            Dimensions=dimensions,
            StartTime=start,
            EndTime=end,
            Period=max(60, period),
            Statistics=[stat],
        )
        dps: list[dict[str, Any]] = sorted(
            resp.get("Datapoints", []),
            key=lambda d: d.get("Timestamp", datetime.min.replace(tzinfo=timezone.utc)),
        )
        vals = [float(dp[stat]) for dp in dps if stat in dp]
        unit = str(dps[-1].get("Unit", "None")) if dps else "None"
        return CloudWatchMetricSeries(
            metric_name=metric_name,
            namespace=namespace,
            unit=unit,
            latest_value=round(vals[-1], 4) if vals else None,
            average_value=round(sum(vals) / len(vals), 4) if vals else None,
            maximum_value=round(max(vals), 4) if vals else None,
            datapoints=dps,
        )

    def get_cluster_metrics(self, *, hours: int = 24, period: int = 300) -> ClusterMetrics:
        """Collect CloudWatch infrastructure metrics for Provisioned or Serverless targets."""
        target_id = self._target_id()
        is_prov = self._config.deployment_type == DeploymentType.PROVISIONED
        namespace = "AWS/Redshift" if is_prov else "AWS/Redshift-Serverless"
        dim_name = "ClusterIdentifier" if is_prov else "Workgroup"
        dimensions = [{"Name": dim_name, "Value": target_id}]
        specs = _PROVISIONED_CW_METRICS if is_prov else _SERVERLESS_CW_METRICS

        series: dict[str, CloudWatchMetricSeries] = {}
        values: dict[str, float | None] = {}
        try:
            for cw_name, attr_name, stat in specs:
                s = self._fetch_cw_series(
                    namespace=namespace,
                    metric_name=cw_name,
                    dimensions=dimensions,
                    hours=hours,
                    period=period,
                    stat=stat,
                )
                series[cw_name] = s
                values[attr_name] = s.latest_value
        except (ClientError, BotoCoreError) as exc:
            raise ConnectionError(
                f"Failed fetching CloudWatch metrics: {mask_secrets(str(exc))}"
            ) from exc

        unsupported = (
            ["ComputeCapacity", "QueriesRunning", "QueriesQueued"]
            if is_prov
            else [
                "CPUUtilization",
                "PercentageDiskSpaceUsed",
                "ReadIOPS",
                "WriteIOPS",
                "ReadThroughput",
                "WriteThroughput",
                "NetworkReceiveThroughput",
                "NetworkTransmitThroughput",
                "HealthStatus",
            ]
        )

        return ClusterMetrics(
            target_id=target_id,
            deployment_type=self._config.deployment_type,
            hours=hours,
            period_seconds=period,
            cpu_utilization_pct=values.get("cpu_utilization_pct"),
            database_connections=values.get("database_connections"),
            percentage_disk_space_used=values.get("percentage_disk_space_used"),
            read_iops=values.get("read_iops"),
            write_iops=values.get("write_iops"),
            read_throughput_bps=values.get("read_throughput_bps"),
            write_throughput_bps=values.get("write_throughput_bps"),
            network_receive_bps=values.get("network_receive_bps"),
            network_transmit_bps=values.get("network_transmit_bps"),
            health_status=values.get("health_status"),
            compute_capacity_rpus=values.get("compute_capacity_rpus"),
            queries_running=values.get("queries_running"),
            queries_queued=values.get("queries_queued"),
            series=series,
            unsupported_metrics=unsupported,
        )

    def get_cpu_utilization(self, *, hours: int = 24, period: int = 300) -> CloudWatchMetricSeries:
        """Fetch CPUUtilization series (Provisioned only)."""
        if self._config.deployment_type != DeploymentType.PROVISIONED:
            raise UnsupportedCapabilityError(
                "CPUUtilization is only exposed for Provisioned clusters; "
                "use get_serverless_metrics() for Serverless workgroups."
            )
        return self._fetch_cw_series(
            namespace="AWS/Redshift",
            metric_name="CPUUtilization",
            dimensions=[{"Name": "ClusterIdentifier", "Value": self._target_id()}],
            hours=hours,
            period=period,
            stat="Average",
        )

    def get_storage_utilization(
        self, *, hours: int = 24, period: int = 300
    ) -> CloudWatchMetricSeries:
        """Fetch PercentageDiskSpaceUsed series (Provisioned only)."""
        if self._config.deployment_type != DeploymentType.PROVISIONED:
            raise UnsupportedCapabilityError(
                "PercentageDiskSpaceUsed is only exposed for Provisioned clusters."
            )
        return self._fetch_cw_series(
            namespace="AWS/Redshift",
            metric_name="PercentageDiskSpaceUsed",
            dimensions=[{"Name": "ClusterIdentifier", "Value": self._target_id()}],
            hours=hours,
            period=period,
            stat="Average",
        )

    def get_connection_metrics(
        self, *, hours: int = 24, period: int = 300
    ) -> CloudWatchMetricSeries:
        """Fetch DatabaseConnections series for Provisioned or Serverless."""
        is_prov = self._config.deployment_type == DeploymentType.PROVISIONED
        return self._fetch_cw_series(
            namespace="AWS/Redshift" if is_prov else "AWS/Redshift-Serverless",
            metric_name="DatabaseConnections",
            dimensions=[
                {
                    "Name": "ClusterIdentifier" if is_prov else "Workgroup",
                    "Value": self._target_id(),
                }
            ],
            hours=hours,
            period=period,
            stat="Average",
        )

    def get_serverless_metrics(self, *, hours: int = 24, period: int = 300) -> ClusterMetrics:
        """Fetch Serverless ComputeCapacity, connections, and query concurrency metrics."""
        if self._config.deployment_type != DeploymentType.SERVERLESS:
            raise UnsupportedCapabilityError(
                "get_serverless_metrics() is only supported on Redshift Serverless workgroups."
            )
        return self.get_cluster_metrics(hours=hours, period=period)

    def collect(self, *, hours: int = 24, period: int = 300) -> ClusterMetrics:
        return self.get_cluster_metrics(hours=hours, period=period)
