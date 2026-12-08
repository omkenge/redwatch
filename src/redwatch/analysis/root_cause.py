"""Deterministic cross-signal root-cause correlation engine."""

from __future__ import annotations

from typing import Any

from redwatch.core.models import Finding, RootCauseHypothesis


def correlate_root_causes(
    findings: list[Finding],
    *,
    metrics: dict[str, Any] | None = None,
) -> list[RootCauseHypothesis]:
    """Correlate observed findings into explainable root-cause hypotheses without guessing."""
    by_rule = {f.rule_id for f in findings}
    hypotheses: list[RootCauseHypothesis] = []
    supporting = metrics or {}

    query_ids = sorted(
        {
            int(f.evidence["query_id"])
            for f in findings
            if isinstance(f.evidence.get("query_id"), int)
        }
    )
    tables = sorted(
        {
            f.affected_resource
            for f in findings
            if f.category in {"table_health", "storage"} and "." in f.affected_resource
        }
    )

    if ("WORKLOAD_QUEUEING" in by_rule or "HIGH_CPU" in by_rule) and "SLOW_QUERY" in by_rule:
        hypotheses.append(
            RootCauseHypothesis(
                hypothesis=(
                    "Potential cluster workload contention. Observed slow queries coincided with "
                    "elevated queue times and/or high CPU utilization."
                ),
                confidence=0.82,
                supporting_metrics={
                    k: v
                    for k, v in supporting.items()
                    if k in {"cpu_utilization_pct", "avg_queue_seconds", "queued_queries"}
                },
                related_query_ids=query_ids,
                recommended_investigation=[
                    "Inspect WLM queue concurrency and short-query acceleration (SQA) settings.",
                    "Stagger overlapping ETL and BI dashboard schedules during peak windows.",
                ],
            )
        )

    if "DISK_SPILL" in by_rule and (
        "HIGH_SCAN_VOLUME" in by_rule
        or "TABLE_SKEW" in by_rule
        or "TABLE_UNSORTED" in by_rule
    ):
        hypotheses.append(
            RootCauseHypothesis(
                hypothesis=(
                    "Potential memory pressure and suboptimal physical layout. High scan volumes "
                    "and disk-based spills occurred alongside table skew or unsorted rows."
                ),
                confidence=0.78,
                supporting_metrics={
                    k: v
                    for k, v in supporting.items()
                    if k in {"total_spill_mb", "total_input_mb", "unsorted_pct", "skew_rows"}
                },
                related_query_ids=query_ids,
                related_tables=tables,
                recommended_investigation=[
                    (
                        "Inspect join keys, DISTSTYLE/DISTKEY alignment, "
                        "and sort keys on affected tables."
                    ),
                    (
                        "Consider VACUUM SORT ONLY / ANALYZE on tables "
                        "with high unsorted or stale stats."
                    ),
                ],
            )
        )

    if "STORAGE_PRESSURE" in by_rule and "TABLE_GROWTH_ANOMALY" in by_rule:
        hypotheses.append(
            RootCauseHypothesis(
                hypothesis=(
                    "Potential storage capacity exhaustion driven by abnormal table growth."
                ),
                confidence=0.85,
                supporting_metrics={
                    k: v
                    for k, v in supporting.items()
                    if k in {"percentage_disk_space_used", "total_size_gb"}
                },
                related_tables=tables,
                recommended_investigation=[
                    "Audit recent bulk loads on rapidly growing tables for duplicate ingestion.",
                    (
                        "Check whether temporary staging tables or deleted rows "
                        "require cleanup/VACUUM."
                    ),
                ],
            )
        )

    if "QUERY_FAILURE_SPIKE" in by_rule:
        hypotheses.append(
            RootCauseHypothesis(
                hypothesis=(
                    "Elevated query failure rate detected across the inspected time window."
                ),
                confidence=0.9,
                supporting_metrics={
                    k: v
                    for k, v in supporting.items()
                    if k in {"failure_rate_pct", "failed_queries"}
                },
                related_query_ids=query_ids,
                recommended_investigation=[
                    "Review failed query error messages via get_failed_queries().",
                    "Check for WLM statement timeouts, lock contention, or permission changes.",
                ],
            )
        )

    return hypotheses
