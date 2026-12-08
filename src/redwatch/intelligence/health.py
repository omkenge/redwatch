"""Explainable health score calculation with per-factor breakdown."""

from __future__ import annotations

from redwatch.core.models import Finding, HealthFactor, HealthScore, Severity

_SEVERITY_PENALTY: dict[Severity, float] = {
    Severity.INFO: 0.0,
    Severity.LOW: 4.0,
    Severity.MEDIUM: 10.0,
    Severity.HIGH: 20.0,
    Severity.CRITICAL: 35.0,
}


def compute_health_score(findings: list[Finding]) -> HealthScore:
    """Compute a 0-100 explainable health score grouped by observability category."""
    categories = (
        "query_performance",
        "query_resources",
        "table_health",
        "cluster",
        "storage",
        "workload",
    )
    penalties: dict[str, float] = {c: 0.0 for c in categories}
    counts: dict[str, int] = {c: 0 for c in categories}

    for f in findings:
        cat = f.category if f.category in penalties else "workload"
        penalties[cat] += _SEVERITY_PENALTY.get(f.severity, 10.0)
        counts[cat] += 1

    factors: list[HealthFactor] = []
    weight = round(1.0 / len(categories), 4)
    total_weighted = 0.0
    for cat in categories:
        cat_score = max(0.0, round(100.0 - penalties[cat], 2))
        total_weighted += cat_score * weight
        factors.append(
            HealthFactor(
                factor=cat,
                score=cat_score,
                weight=weight,
                detail=f"{counts[cat]} finding(s) detected in {cat}",
            )
        )

    overall = round(min(100.0, max(0.0, total_weighted)), 2)
    status = "HEALTHY" if overall >= 80.0 else ("DEGRADED" if overall >= 50.0 else "CRITICAL")
    return HealthScore(overall_score=overall, status=status, factors=factors)
