"""Workload management (WLM) and concurrency observability collector."""

from __future__ import annotations

from redwatch.config import DeploymentType, RedwatchConfig
from redwatch.core.base import BaseCollector
from redwatch.core.connection import RedshiftConnection
from redwatch.core.models import WlmQueueStat, WorkloadSummary
from redwatch.exceptions import PermissionError, QueryExecutionError, UnsupportedCapabilityError
from redwatch.sql import (
    build_provisioned_wlm_queue_sql,
    build_serverless_workload_breakdown_sql,
    build_workload_summary_sql,
)


class WorkloadCollector(BaseCollector):
    """Collects Redshift WLM queue statistics and workload concurrency metrics."""

    name = "workload"

    def __init__(self, connection: RedshiftConnection, config: RedwatchConfig) -> None:
        self._conn = connection
        self._config = config

    def get_wlm_metrics(self, *, hours: int = 24) -> list[WlmQueueStat]:
        """Fetch Provisioned WLM service-class metrics (raises if Serverless)."""
        if self._config.deployment_type != DeploymentType.PROVISIONED:
            raise UnsupportedCapabilityError(
                "Provisioned WLM service-class metrics (STL_WLM_QUERY) are not exposed on "
                "Redshift Serverless; use get_queue_statistics() or get_workload_summary()."
            )
        sql = build_provisioned_wlm_queue_sql(hours=hours)
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-wlm-metrics")
        return [
            WlmQueueStat(
                service_class=row.get("service_class") or "default",
                query_count=int(row.get("query_count") or 0),
                completed_count=int(row.get("completed_count") or 0),
                failed_count=int(row.get("failed_count") or 0),
                avg_execution_seconds=round(float(row.get("avg_execution_seconds") or 0.0), 4),
                avg_queue_seconds=round(float(row.get("avg_queue_seconds") or 0.0), 4),
                max_queue_seconds=round(float(row.get("max_queue_seconds") or 0.0), 4),
            )
            for row in rows
        ]

    def get_queue_statistics(self, *, hours: int = 24) -> list[WlmQueueStat]:
        """Fetch deployment-appropriate queue/workload breakdown statistics."""
        if self._config.deployment_type == DeploymentType.PROVISIONED:
            try:
                return self.get_wlm_metrics(hours=hours)
            except (PermissionError, QueryExecutionError):
                pass
        sql = build_serverless_workload_breakdown_sql(hours=hours)
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-queue-stats")
        return [
            WlmQueueStat(
                service_class=str(row.get("service_class") or "OTHER"),
                query_count=int(row.get("query_count") or 0),
                completed_count=int(row.get("completed_count") or 0),
                failed_count=int(row.get("failed_count") or 0),
                avg_execution_seconds=round(float(row.get("avg_execution_seconds") or 0.0), 4),
                avg_queue_seconds=round(float(row.get("avg_queue_seconds") or 0.0), 4),
                max_queue_seconds=round(float(row.get("max_queue_seconds") or 0.0), 4),
            )
            for row in rows
        ]

    def get_workload_summary(self, *, hours: int = 24) -> WorkloadSummary:
        """Aggregate overall concurrency, failures, queue wait, and P95 execution latency."""
        sql = build_workload_summary_sql(hours=hours)
        rows = self._conn.execute_read_only(sql, statement_name="redwatch-workload-summary")
        row = rows[0] if rows else {}
        total = int(row.get("total_queries") or 0)
        failed = int(row.get("failed_queries") or 0)
        queues = self.get_queue_statistics(hours=hours)
        return WorkloadSummary(
            deployment_type=self._config.deployment_type,
            hours=hours,
            total_queries=total,
            running_queries=int(row.get("running_queries") or 0),
            queued_queries=int(row.get("queued_queries") or 0),
            completed_queries=int(row.get("completed_queries") or 0),
            failed_queries=failed,
            cancelled_queries=int(row.get("cancelled_queries") or 0),
            failure_rate_pct=round((failed / total) * 100.0, 4) if total > 0 else 0.0,
            avg_execution_seconds=round(float(row.get("avg_execution_seconds") or 0.0), 4),
            p95_execution_seconds=round(float(row.get("p95_execution_seconds") or 0.0), 4),
            avg_queue_seconds=round(float(row.get("avg_queue_seconds") or 0.0), 4),
            max_queue_seconds=round(float(row.get("max_queue_seconds") or 0.0), 4),
            queues=queues,
        )

    def collect(self, *, hours: int = 24) -> WorkloadSummary:
        return self.get_workload_summary(hours=hours)
