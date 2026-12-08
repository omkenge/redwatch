"""Deep query performance analyzer."""

from __future__ import annotations

from typing import Any

from redwatch.analysis.root_cause import correlate_root_causes
from redwatch.collectors.queries import QueryCollector
from redwatch.config import RedwatchConfig
from redwatch.core.models import QueryExecutionStats, QueryRecord
from redwatch.core.results import QueryAnalysisResult
from redwatch.exceptions import QueryExecutionError
from redwatch.history.base import HistoryStore
from redwatch.intelligence import (
    RuleContext,
    RuleRegistry,
    compute_health_score,
    detect_anomalies,
    extract_recommendations,
)


class QueryAnalyzer:
    """Performs deep single-query performance and regression diagnostics."""

    def __init__(
        self,
        queries: QueryCollector,
        config: RedwatchConfig,
        rules: RuleRegistry,
        history: HistoryStore | None = None,
    ) -> None:
        self._queries = queries
        self._config = config
        self._rules = rules
        self._history = history

    def analyze_query(
        self,
        query_id: int,
        *,
        include_explain: bool = False,
    ) -> QueryAnalysisResult:
        """Collect query metadata, step stats, optional baseline regression, and findings."""
        rec: QueryRecord | None = self._queries.get_query_record(query_id)
        if rec is None:
            raise QueryExecutionError(f"Query {query_id} was not found in recent Redshift history")

        stats: QueryExecutionStats = self._queries.get_query_execution_stats(
            query_id=query_id, include_explain=include_explain
        )
        baselines: dict[int, float] = {}
        if self._history is not None:
            b = self._history.get_query_baseline(query_id)
            if b is not None:
                baselines[query_id] = b

        ctx = RuleContext(
            queries=[rec],
            query_stats={query_id: stats},
            query_baselines=baselines,
        )
        findings = detect_anomalies(ctx, registry=self._rules, rule_configs=self._config.rules)
        metrics: dict[str, Any] = {
            "query_id": query_id,
            "execution_seconds": rec.execution_seconds,
            "queue_seconds": rec.queue_seconds,
            "total_input_mb": stats.total_input_mb,
            "total_spill_mb": stats.total_spill_mb,
            "has_disk_spill": stats.has_disk_spill,
            "total_steps": stats.total_steps,
        }
        if query_id in baselines:
            metrics["baseline_seconds"] = baselines[query_id]

        recs = extract_recommendations(findings)
        root_causes = correlate_root_causes(findings, metrics=metrics)
        health = compute_health_score(findings)

        if not findings:
            summary = (
                f"Query {query_id} completed in {rec.execution_seconds:.2f}s "
                f"(scan={stats.total_input_mb:.1f} MB, spill={stats.total_spill_mb:.1f} MB) "
                "with no threshold anomalies detected."
            )
        else:
            issue_names = ", ".join(f.rule_id for f in findings)
            summary = (
                f"Query {query_id} ({rec.execution_seconds:.2f}s) triggered {len(findings)} "
                f"diagnostic finding(s): {issue_names}."
            )

        return QueryAnalysisResult(
            summary=summary,
            metrics=metrics,
            findings=findings,
            recommendations=recs,
            evidence={
                "query_type": rec.query_type,
                "status": rec.status,
                "steps": stats.total_steps,
            },
            health_score=health,
            root_causes=root_causes,
            query=rec,
            execution_metrics=stats,
            performance_issues=findings,
        )
