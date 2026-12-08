"""Capability registry and SQL compatibility metadata for Provisioned and Serverless."""

from __future__ import annotations

from dataclasses import dataclass

from redwatch.types import RedshiftDeploymentType


@dataclass(frozen=True)
class CollectorCapability:
    """Declares SQL sources, CloudWatch namespaces, and compatibility notes."""

    collector_name: str
    deployment_type: RedshiftDeploymentType
    sql_file: str | None
    system_views: tuple[str, ...]
    cloudwatch_namespace: str | None = None
    notes: str = ""


_CAPABILITIES: tuple[CollectorCapability, ...] = (
    CollectorCapability(
        collector_name="storage",
        deployment_type=RedshiftDeploymentType.PROVISIONED,
        sql_file="storage.sql",
        system_views=("svv_table_info",),
        notes="Requires superuser or SELECT on svv_table_info.",
    ),
    CollectorCapability(
        collector_name="storage",
        deployment_type=RedshiftDeploymentType.SERVERLESS,
        sql_file="storage.sql",
        system_views=("svv_table_info",),
        notes="Works on Redshift Serverless with SELECT on svv_table_info.",
    ),
    CollectorCapability(
        collector_name="query_performance",
        deployment_type=RedshiftDeploymentType.PROVISIONED,
        sql_file="query_performance.sql",
        system_views=("sys_query_history",),
        notes="Uses unified SYS_QUERY_HISTORY view.",
    ),
    CollectorCapability(
        collector_name="query_performance",
        deployment_type=RedshiftDeploymentType.SERVERLESS,
        sql_file="query_performance.sql",
        system_views=("sys_query_history",),
        notes="Uses unified SYS_QUERY_HISTORY view.",
    ),
    CollectorCapability(
        collector_name="query_resource",
        deployment_type=RedshiftDeploymentType.PROVISIONED,
        sql_file="query_resource.sql",
        system_views=("sys_query_history", "sys_query_detail"),
        notes="Uses SYS_QUERY_HISTORY + SYS_QUERY_DETAIL for scan & spill metrics.",
    ),
    CollectorCapability(
        collector_name="query_resource",
        deployment_type=RedshiftDeploymentType.SERVERLESS,
        sql_file="query_resource.sql",
        system_views=("sys_query_history", "sys_query_detail"),
        notes="Uses SYS_QUERY_HISTORY + SYS_QUERY_DETAIL for scan & spill metrics.",
    ),
    CollectorCapability(
        collector_name="cluster_health",
        deployment_type=RedshiftDeploymentType.PROVISIONED,
        sql_file="cluster_health_probe.sql",
        system_views=("sys_session_history",),
        cloudwatch_namespace="AWS/Redshift",
        notes="Reads CPUUtilization, PercentageDiskSpaceUsed, DatabaseConnections, HealthStatus.",
    ),
    CollectorCapability(
        collector_name="cluster_health",
        deployment_type=RedshiftDeploymentType.SERVERLESS,
        sql_file="cluster_health_probe.sql",
        system_views=("sys_session_history",),
        cloudwatch_namespace="AWS/Redshift-Serverless",
        notes="Reads ComputeCapacity, DatabaseConnections, QueriesRunning, QueriesQueued.",
    ),
    CollectorCapability(
        collector_name="workload",
        deployment_type=RedshiftDeploymentType.PROVISIONED,
        sql_file="workload.sql",
        system_views=("sys_query_history",),
    ),
    CollectorCapability(
        collector_name="workload",
        deployment_type=RedshiftDeploymentType.SERVERLESS,
        sql_file="workload.sql",
        system_views=("sys_query_history",),
    ),
    CollectorCapability(
        collector_name="table_health",
        deployment_type=RedshiftDeploymentType.PROVISIONED,
        sql_file="table_health.sql",
        system_views=("svv_table_info",),
    ),
    CollectorCapability(
        collector_name="table_health",
        deployment_type=RedshiftDeploymentType.SERVERLESS,
        sql_file="table_health.sql",
        system_views=("svv_table_info",),
    ),
    CollectorCapability(
        collector_name="kpi",
        deployment_type=RedshiftDeploymentType.PROVISIONED,
        sql_file="kpi.sql",
        system_views=("sys_query_history", "sys_query_detail"),
        notes="Computes VP, Data Engineering, DBA, and FinOps KPIs plus custom SQL KPIs.",
    ),
    CollectorCapability(
        collector_name="kpi",
        deployment_type=RedshiftDeploymentType.SERVERLESS,
        sql_file="kpi.sql",
        system_views=("sys_query_history", "sys_query_detail"),
        notes="Computes VP, Data Engineering, DBA, and FinOps KPIs plus custom SQL KPIs.",
    ),
)

_CAPABILITY_INDEX: dict[tuple[str, RedshiftDeploymentType], CollectorCapability] = {
    (cap.collector_name, cap.deployment_type): cap for cap in _CAPABILITIES
}


def get_capability(
    collector_name: str,
    deployment_type: RedshiftDeploymentType,
) -> CollectorCapability | None:
    """Return compatibility metadata for a collector and deployment type."""
    return _CAPABILITY_INDEX.get((collector_name.strip().lower(), deployment_type))


def list_capabilities() -> tuple[CollectorCapability, ...]:
    """Return all registered collector capabilities."""
    return _CAPABILITIES
