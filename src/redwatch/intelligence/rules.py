"""Deterministic Redwatch intelligence rules engine and extensible rule registry."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from redwatch.config import RuleThresholdConfig
from redwatch.core.models import (
    ClusterMetrics,
    Finding,
    QueryExecutionStats,
    QueryRecord,
    Severity,
    TableInfo,
    WorkloadSummary,
)


@dataclass
class RuleContext:
    """Observed telemetry passed to deterministic intelligence rules."""

    cluster_metrics: ClusterMetrics | None = None
    queries: list[QueryRecord] = field(default_factory=list)
    query_stats: dict[int, QueryExecutionStats] = field(default_factory=dict)
    tables: list[TableInfo] = field(default_factory=list)
    workload: WorkloadSummary | None = None
    query_baselines: dict[int, float] = field(default_factory=dict)
    table_previous_sizes_mb: dict[str, float] = field(default_factory=dict)


class Rule(Protocol):
    """Protocol implemented by built-in and developer-defined Redwatch rules."""

    rule_id: str
    rule_name: str
    description: str
    category: str
    severity: Severity

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        """Evaluate observed telemetry and return zero or more Findings."""


@dataclass
class SlowQueryRule:
    rule_id: str = "SLOW_QUERY"
    rule_name: str = "Slow Query Execution"
    description: str = "Detects queries exceeding the execution duration threshold."
    category: str = "query_performance"
    severity: Severity = Severity.HIGH

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        threshold = config.threshold_seconds or 60.0
        findings: list[Finding] = []
        for q in context.queries:
            if q.execution_seconds > threshold:
                findings.append(
                    Finding(
                        rule_id=self.rule_id,
                        rule_name=self.rule_name,
                        category=self.category,
                        severity=(
                            Severity.CRITICAL
                            if q.execution_seconds >= threshold * 3
                            else self.severity
                        ),
                        title=f"Slow query {q.query_id} ({q.execution_seconds:.2f}s)",
                        description=(
                            f"Query {q.query_id} executed in {q.execution_seconds:.2f}s, "
                            f"exceeding threshold {threshold:.1f}s."
                        ),
                        observed_value=q.execution_seconds,
                        threshold_value=threshold,
                        evidence={
                            "query_id": q.query_id,
                            "query_type": q.query_type,
                            "queue_seconds": q.queue_seconds,
                            "status": q.status,
                        },
                        confidence=0.95,
                        recommendation=(
                            "Inspect query execution steps for sequential scans, disk spills, "
                            "missing sort keys, or redistribution joins."
                        ),
                        affected_resource=f"query:{q.query_id}",
                    )
                )
        return findings


@dataclass
class QueryRegressionRule:
    rule_id: str = "QUERY_REGRESSION"
    rule_name: str = "Query Performance Regression"
    description: str = "Detects queries running slower than their stored historical baseline."
    category: str = "query_performance"
    severity: Severity = Severity.HIGH

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        multiplier = config.multiplier or 1.5
        findings: list[Finding] = []
        for q in context.queries:
            baseline = context.query_baselines.get(q.query_id)
            if baseline is None or baseline <= 0:
                continue
            ratio = q.execution_seconds / baseline
            if ratio >= multiplier:
                findings.append(
                    Finding(
                        rule_id=self.rule_id,
                        rule_name=self.rule_name,
                        category=self.category,
                        severity=self.severity,
                        title=f"Query {q.query_id} regressed ({ratio:.2f}x baseline)",
                        description=(
                            f"Query execution time ({q.execution_seconds:.2f}s) increased "
                            f"compared with its historical baseline ({baseline:.2f}s)."
                        ),
                        observed_value=round(ratio, 3),
                        threshold_value=multiplier,
                        evidence={
                            "query_id": q.query_id,
                            "current_seconds": q.execution_seconds,
                            "baseline_seconds": baseline,
                        },
                        confidence=0.85,
                        recommendation=(
                            "Compare recent input volume, queue wait time, and EXPLAIN plans "
                            "against earlier runs."
                        ),
                        affected_resource=f"query:{q.query_id}",
                    )
                )
        return findings


@dataclass
class HighScanVolumeRule:
    rule_id: str = "HIGH_SCAN_VOLUME"
    rule_name: str = "High Query Scan Volume"
    description: str = "Detects queries scanning excessive data volume."
    category: str = "query_resources"
    severity: Severity = Severity.MEDIUM

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        threshold_mb = config.threshold_mb or 5120.0
        findings: list[Finding] = []
        for q in context.queries:
            scan_mb: float | None = None
            stats = context.query_stats.get(q.query_id)
            if stats is not None:
                scan_mb = stats.total_input_mb
            elif q.scanned_bytes is not None:
                scan_mb = q.scanned_bytes / (1024.0 * 1024.0)
            if scan_mb is not None and scan_mb > threshold_mb:
                findings.append(
                    Finding(
                        rule_id=self.rule_id,
                        rule_name=self.rule_name,
                        category=self.category,
                        severity=self.severity,
                        title=f"High scan volume on query {q.query_id} ({scan_mb:.1f} MB)",
                        description=(
                            f"Query {q.query_id} scanned {scan_mb:.1f} MB, "
                            f"above {threshold_mb:.1f} MB."
                        ),
                        observed_value=round(scan_mb, 2),
                        threshold_value=threshold_mb,
                        evidence={"query_id": q.query_id, "returned_rows": q.returned_rows},
                        confidence=0.9,
                        recommendation=(
                            "Review filter predicates, sort keys, and zone-map pruning to "
                            "reduce full table scans."
                        ),
                        affected_resource=f"query:{q.query_id}",
                    )
                )
        return findings


@dataclass
class DiskSpillRule:
    rule_id: str = "DISK_SPILL"
    rule_name: str = "Disk-Based Query Spill"
    description: str = "Detects queries performing disk-based sorts, hashes, or aggregations."
    category: str = "query_resources"
    severity: Severity = Severity.HIGH

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        threshold_mb = config.threshold_mb or 100.0
        findings: list[Finding] = []
        for q in context.queries:
            stats = context.query_stats.get(q.query_id)
            spill_mb = stats.total_spill_mb if stats is not None else q.spill_mb
            is_disk = (
                (stats.has_disk_spill if stats is not None else q.is_disk_based) or spill_mb > 0
            )
            if is_disk and spill_mb >= threshold_mb:
                findings.append(
                    Finding(
                        rule_id=self.rule_id,
                        rule_name=self.rule_name,
                        category=self.category,
                        severity=self.severity,
                        title=f"Disk spill detected on query {q.query_id} ({spill_mb:.1f} MB)",
                        description=(
                            f"Query {q.query_id} spilled {spill_mb:.1f} MB to disk "
                            "during execution."
                        ),
                        observed_value=round(spill_mb, 2),
                        threshold_value=threshold_mb,
                        evidence={"query_id": q.query_id, "is_disk_based": is_disk},
                        confidence=0.95,
                        recommendation=(
                            "Investigate join cardinality, distribution keys, WLM memory "
                            "allocation, or query slot count."
                        ),
                        affected_resource=f"query:{q.query_id}",
                    )
                )
        return findings


@dataclass
class TableSkewRule:
    rule_id: str = "TABLE_SKEW"
    rule_name: str = "Table Distribution Skew"
    description: str = "Detects uneven row distribution across Redshift slices."
    category: str = "table_health"
    severity: Severity = Severity.MEDIUM

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        threshold = config.threshold_ratio or 4.0
        findings: list[Finding] = []
        for tbl in context.tables:
            if tbl.skew_rows is not None and tbl.skew_rows >= threshold:
                fq = f"{tbl.schema_name}.{tbl.table_name}"
                findings.append(
                    Finding(
                        rule_id=self.rule_id,
                        rule_name=self.rule_name,
                        category=self.category,
                        severity=self.severity,
                        title=f"Distribution skew on {fq} (skew_rows={tbl.skew_rows:.2f})",
                        description=(
                            f"Table {fq} has row skew ratio {tbl.skew_rows:.2f} under "
                            f"DISTSTYLE {tbl.diststyle}."
                        ),
                        observed_value=tbl.skew_rows,
                        threshold_value=threshold,
                        evidence={"diststyle": tbl.diststyle, "size_mb": tbl.size_mb},
                        confidence=0.85,
                        recommendation=(
                            "Evaluate a higher-cardinality DISTKEY or DISTSTYLE EVEN/AUTO "
                            "to balance slice storage and parallel scans."
                        ),
                        affected_resource=fq,
                    )
                )
        return findings


@dataclass
class TableUnsortedRule:
    rule_id: str = "TABLE_UNSORTED"
    rule_name: str = "High Unsorted Row Percentage"
    description: str = "Detects tables with high unsorted row percentage impacting sort-key scans."
    category: str = "table_health"
    severity: Severity = Severity.MEDIUM

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        threshold = config.threshold_percent or 20.0
        findings: list[Finding] = []
        for tbl in context.tables:
            if tbl.unsorted_pct is not None and tbl.unsorted_pct >= threshold:
                fq = f"{tbl.schema_name}.{tbl.table_name}"
                findings.append(
                    Finding(
                        rule_id=self.rule_id,
                        rule_name=self.rule_name,
                        category=self.category,
                        severity=self.severity,
                        title=f"Unsorted rows on {fq} ({tbl.unsorted_pct:.1f}%)",
                        description=(
                            f"Table {fq} has {tbl.unsorted_pct:.1f}% unsorted rows "
                            f"(sortkey1={tbl.sortkey1 or 'NONE'})."
                        ),
                        observed_value=tbl.unsorted_pct,
                        threshold_value=threshold,
                        evidence={
                            "sortkey1": tbl.sortkey1,
                            "vacuum_sort_benefit_pct": tbl.vacuum_sort_benefit_pct,
                        },
                        confidence=0.95,
                        recommendation=f"Investigate running VACUUM SORT ONLY on {fq}.",
                        affected_resource=fq,
                    )
                )
        return findings


@dataclass
class StaleStatisticsRule:
    rule_id: str = "STALE_STATISTICS"
    rule_name: str = "Stale Table Statistics"
    description: str = "Detects tables whose planner statistics are outdated (high stats_off)."
    category: str = "table_health"
    severity: Severity = Severity.MEDIUM

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        threshold = config.threshold_percent or 10.0
        findings: list[Finding] = []
        for tbl in context.tables:
            if tbl.stats_off_pct is not None and tbl.stats_off_pct >= threshold:
                fq = f"{tbl.schema_name}.{tbl.table_name}"
                findings.append(
                    Finding(
                        rule_id=self.rule_id,
                        rule_name=self.rule_name,
                        category=self.category,
                        severity=self.severity,
                        title=f"Stale statistics on {fq} (stats_off={tbl.stats_off_pct:.1f}%)",
                        description=(
                            f"Table {fq} reports stats_off={tbl.stats_off_pct:.1f}%, which "
                            "may cause suboptimal query planner join/scan choices."
                        ),
                        observed_value=tbl.stats_off_pct,
                        threshold_value=threshold,
                        evidence={"row_count": tbl.row_count, "size_mb": tbl.size_mb},
                        confidence=0.9,
                        recommendation=f"Investigate running ANALYZE on {fq}.",
                        affected_resource=fq,
                    )
                )
        return findings


@dataclass
class HighCpuRule:
    rule_id: str = "HIGH_CPU"
    rule_name: str = "High Cluster CPU Utilization"
    description: str = "Detects elevated Provisioned cluster CPU utilization."
    category: str = "cluster"
    severity: Severity = Severity.HIGH

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        m = context.cluster_metrics
        if m is None or m.cpu_utilization_pct is None:
            return []
        threshold = config.threshold_percent or 85.0
        if m.cpu_utilization_pct >= threshold:
            return [
                Finding(
                    rule_id=self.rule_id,
                    rule_name=self.rule_name,
                    category=self.category,
                    severity=Severity.CRITICAL if m.cpu_utilization_pct >= 95.0 else self.severity,
                    title=f"High cluster CPU ({m.cpu_utilization_pct:.1f}%)",
                    description=(
                        f"Cluster {m.target_id} CPU utilization is {m.cpu_utilization_pct:.1f}% "
                        f"(threshold {threshold:.1f}%)."
                    ),
                    observed_value=m.cpu_utilization_pct,
                    threshold_value=threshold,
                    evidence={"database_connections": m.database_connections},
                    confidence=0.95,
                    recommendation=(
                        "Check concurrent heavy scans, nested-loop joins, "
                        "or WLM concurrency limits."
                    ),
                    affected_resource=m.target_id,
                )
            ]
        return []


@dataclass
class StoragePressureRule:
    rule_id: str = "STORAGE_PRESSURE"
    rule_name: str = "High Cluster Storage Utilization"
    description: str = "Detects high disk space consumption on Provisioned Redshift nodes."
    category: str = "storage"
    severity: Severity = Severity.HIGH

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        m = context.cluster_metrics
        if m is None or m.percentage_disk_space_used is None:
            return []
        threshold = config.threshold_percent or 85.0
        if m.percentage_disk_space_used >= threshold:
            return [
                Finding(
                    rule_id=self.rule_id,
                    rule_name=self.rule_name,
                    category=self.category,
                    severity=Severity.CRITICAL
                    if m.percentage_disk_space_used >= 95.0
                    else self.severity,
                    title=f"Storage pressure ({m.percentage_disk_space_used:.1f}% used)",
                    description=(
                        f"Cluster {m.target_id} disk space used is "
                        f"{m.percentage_disk_space_used:.1f}% (threshold {threshold:.1f}%)."
                    ),
                    observed_value=m.percentage_disk_space_used,
                    threshold_value=threshold,
                    evidence={"target_id": m.target_id},
                    confidence=0.95,
                    recommendation=(
                        "Audit largest tables, stale staging tables, and VACUUM DELETE needs."
                    ),
                    affected_resource=m.target_id,
                )
            ]
        return []


@dataclass
class WorkloadQueueingRule:
    rule_id: str = "WORKLOAD_QUEUEING"
    rule_name: str = "Workload Queueing Contention"
    description: str = "Detects elevated average query queue wait times."
    category: str = "workload"
    severity: Severity = Severity.HIGH

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        w = context.workload
        if w is None:
            return []
        threshold = config.threshold_seconds or 10.0
        if w.avg_queue_seconds >= threshold:
            return [
                Finding(
                    rule_id=self.rule_id,
                    rule_name=self.rule_name,
                    category=self.category,
                    severity=self.severity,
                    title=f"Elevated workload queue time ({w.avg_queue_seconds:.2f}s avg)",
                    description=(
                        f"Average queue wait reached {w.avg_queue_seconds:.2f}s "
                        f"(max {w.max_queue_seconds:.2f}s) across {w.total_queries} queries."
                    ),
                    observed_value=w.avg_queue_seconds,
                    threshold_value=threshold,
                    evidence={
                        "queued_queries": w.queued_queries,
                        "max_queue_seconds": w.max_queue_seconds,
                    },
                    confidence=0.9,
                    recommendation=(
                        "Review WLM concurrency/SQAs, workload peak scheduling, or RPU limits."
                    ),
                    affected_resource="workload",
                )
            ]
        return []


@dataclass
class TableGrowthAnomalyRule:
    rule_id: str = "TABLE_GROWTH_ANOMALY"
    rule_name: str = "Abnormal Table Storage Growth"
    description: str = "Detects abnormal table size growth relative to stored historical snapshots."
    category: str = "storage"
    severity: Severity = Severity.MEDIUM

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        threshold = config.threshold_percent or 25.0
        findings: list[Finding] = []
        for tbl in context.tables:
            fq = f"{tbl.schema_name}.{tbl.table_name}"
            prev = context.table_previous_sizes_mb.get(fq)
            if prev is None or prev <= 0:
                continue
            growth_pct = ((tbl.size_mb - prev) / prev) * 100.0
            if growth_pct >= threshold:
                findings.append(
                    Finding(
                        rule_id=self.rule_id,
                        rule_name=self.rule_name,
                        category=self.category,
                        severity=self.severity,
                        title=f"Abnormal growth on {fq} (+{growth_pct:.1f}%)",
                        description=(
                            f"Table {fq} grew from {prev:.1f} MB to {tbl.size_mb:.1f} MB "
                            f"(+{growth_pct:.1f}%)."
                        ),
                        observed_value=round(growth_pct, 2),
                        threshold_value=threshold,
                        evidence={"previous_mb": prev, "current_mb": tbl.size_mb},
                        confidence=0.85,
                        recommendation=(
                            "Verify upstream ingestion deduplication, append loads, or missing "
                            "VACUUM/retention cleanup."
                        ),
                        affected_resource=fq,
                    )
                )
        return findings


@dataclass
class QueryFailureSpikeRule:
    rule_id: str = "QUERY_FAILURE_SPIKE"
    rule_name: str = "Query Failure Rate Spike"
    description: str = "Detects elevated query failure rates across the workload."
    category: str = "workload"
    severity: Severity = Severity.HIGH

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        w = context.workload
        if w is None or w.total_queries == 0:
            return []
        threshold = config.threshold_percent or 10.0
        if w.failure_rate_pct >= threshold:
            return [
                Finding(
                    rule_id=self.rule_id,
                    rule_name=self.rule_name,
                    category=self.category,
                    severity=self.severity,
                    title=f"Elevated query failure rate ({w.failure_rate_pct:.1f}%)",
                    description=(
                        f"{w.failed_queries} of {w.total_queries} queries failed "
                        f"({w.failure_rate_pct:.1f}%)."
                    ),
                    observed_value=w.failure_rate_pct,
                    threshold_value=threshold,
                    evidence={"failed_queries": w.failed_queries, "total_queries": w.total_queries},
                    confidence=0.95,
                    recommendation=(
                        "Inspect recent failed queries and error messages for root cause."
                    ),
                    affected_resource="workload",
                )
            ]
        return []


class RuleRegistry:
    """Registry holding built-in and developer-registered intelligence rules."""

    def __init__(self) -> None:
        self._rules: dict[str, Rule] = {}
        for rule in (
            SlowQueryRule(),
            QueryRegressionRule(),
            HighScanVolumeRule(),
            DiskSpillRule(),
            TableSkewRule(),
            TableUnsortedRule(),
            StaleStatisticsRule(),
            HighCpuRule(),
            StoragePressureRule(),
            WorkloadQueueingRule(),
            TableGrowthAnomalyRule(),
            QueryFailureSpikeRule(),
        ):
            self._rules[rule.rule_id.lower()] = rule

    def register(self, rule: Rule, *, overwrite: bool = True) -> None:
        key = rule.rule_id.strip().lower()
        if not overwrite and key in self._rules:
            raise ValueError(f"Rule '{rule.rule_id}' already registered")
        self._rules[key] = rule

    def list_rules(self) -> list[Rule]:
        return list(self._rules.values())

    def evaluate_all(
        self,
        context: RuleContext,
        rule_configs: dict[str, RuleThresholdConfig],
    ) -> list[Finding]:
        findings: list[Finding] = []
        for key, rule in self._rules.items():
            cfg = rule_configs.get(key) or RuleThresholdConfig(enabled=True)
            if not cfg.enabled:
                continue
            findings.extend(rule.evaluate(context, cfg))
        return findings
