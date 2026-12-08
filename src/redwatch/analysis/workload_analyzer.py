"""Workload management and cluster contention analyzer."""

from __future__ import annotations

from typing import Any

from redwatch.analysis.root_cause import correlate_root_causes
from redwatch.collectors.cluster import ClusterCollector
from redwatch.collectors.queries import QueryCollector
from redwatch.collectors.workload import WorkloadCollector
from redwatch.config import RedwatchConfig
from redwatch.core.results import WorkloadAnalysisResult
from redwatch.intelligence import (
    RuleContext,
    RuleRegistry,
    compute_health_score,
    detect_anomalies,
    extract_recommendations,
)


class WorkloadAnalyzer:
    """Correlates workload concurrency, queue times, failures, and cluster CPU."""

    def __init__(
        self,
        workload: WorkloadCollector,
        queries: QueryCollector,
        cluster: ClusterCollector,
        config: RedwatchConfig,
        rules: RuleRegistry,
    ) -> None:
        self._workload = workload
        self._queries = queries
        self._cluster = cluster
        self._config = config
        self._rules = rules

    def analyze_workload(self, *, hours: int = 24) -> WorkloadAnalysisResult:
        """Analyze workload patterns, queueing bottlenecks, and failure spikes."""
        wl = self._workload.get_workload_summary(hours=hours)
        slow = self._queries.get_slow_queries(
            hours=hours,
            threshold_seconds=(self._config.rules["slow_query"].threshold_seconds or 60.0),
            limit=25,
        )
        cluster_metrics = None
        try:
            cluster_metrics = self._cluster.get_cluster_metrics(hours=hours)
        except Exception:  # noqa: BLE001
            cluster_metrics = None

        ctx = RuleContext(cluster_metrics=cluster_metrics, queries=slow, workload=wl)
        findings = detect_anomalies(ctx, registry=self._rules, rule_configs=self._config.rules)
        metrics: dict[str, Any] = {
            "total_queries": wl.total_queries,
            "running_queries": wl.running_queries,
            "queued_queries": wl.queued_queries,
            "failed_queries": wl.failed_queries,
            "failure_rate_pct": wl.failure_rate_pct,
            "avg_execution_seconds": wl.avg_execution_seconds,
            "p95_execution_seconds": wl.p95_execution_seconds,
            "avg_queue_seconds": wl.avg_queue_seconds,
            "max_queue_seconds": wl.max_queue_seconds,
        }
        if cluster_metrics and cluster_metrics.cpu_utilization_pct is not None:
            metrics["cpu_utilization_pct"] = cluster_metrics.cpu_utilization_pct

        return WorkloadAnalysisResult(
            summary=(
                f"Workload ({hours}h): {wl.total_queries} queries, "
                f"avg_queue={wl.avg_queue_seconds:.2f}s, failure_rate={wl.failure_rate_pct:.1f}%, "
                f"findings={len(findings)}."
            ),
            metrics=metrics,
            findings=findings,
            recommendations=extract_recommendations(findings),
            evidence={"queues": [q.model_dump(mode="json") for q in wl.queues]},
            health_score=compute_health_score(findings),
            root_causes=correlate_root_causes(findings, metrics=metrics),
            workload=wl,
        )
