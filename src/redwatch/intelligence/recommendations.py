"""Prioritized remediation recommendation aggregation."""

from __future__ import annotations

from redwatch.core.models import Finding, Severity

_SEV_ORDER = {
    Severity.CRITICAL: 0,
    Severity.HIGH: 1,
    Severity.MEDIUM: 2,
    Severity.LOW: 3,
    Severity.INFO: 4,
}


def extract_recommendations(findings: list[Finding]) -> list[str]:
    """Deduplicate and order recommendations by highest finding severity first."""
    ordered = sorted(findings, key=lambda f: _SEV_ORDER.get(f.severity, 99))
    seen: set[str] = set()
    recs: list[str] = []
    for f in ordered:
        rec = f.recommendation.strip()
        if rec and rec not in seen:
            seen.add(rec)
            recs.append(rec)
    return recs
