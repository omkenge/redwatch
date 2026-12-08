"""Collector plugin package and default CollectorRegistry discovery."""

from __future__ import annotations

from redwatch.collectors.cluster_health import ClusterHealthCollector
from redwatch.collectors.kpi import (
    KPI_CATALOG,
    KpiCollector,
    KpiDefinition,
    list_kpi_catalog,
    register_kpi,
)
from redwatch.collectors.query_performance import QueryPerformanceCollector
from redwatch.collectors.query_resource import QueryResourceCollector
from redwatch.collectors.storage import StorageCollector
from redwatch.collectors.table_health import TableHealthCollector
from redwatch.collectors.workload import WorkloadCollector
from redwatch.core.registry import CollectorRegistry

BUILTIN_COLLECTORS = (
    StorageCollector,
    QueryPerformanceCollector,
    QueryResourceCollector,
    ClusterHealthCollector,
    WorkloadCollector,
    TableHealthCollector,
    KpiCollector,
)


def create_default_collector_registry() -> CollectorRegistry:
    """Create a CollectorRegistry pre-populated with all built-in RedWatch collectors."""
    registry = CollectorRegistry()
    for collector_cls in BUILTIN_COLLECTORS:
        registry.register(collector_cls.name, collector_cls)
    return registry


__all__ = [
    "BUILTIN_COLLECTORS",
    "KPI_CATALOG",
    "ClusterHealthCollector",
    "KpiCollector",
    "KpiDefinition",
    "QueryPerformanceCollector",
    "QueryResourceCollector",
    "StorageCollector",
    "TableHealthCollector",
    "WorkloadCollector",
    "create_default_collector_registry",
    "list_kpi_catalog",
    "register_kpi",
]
