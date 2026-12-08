"""Rule-driven anomaly detection with optional historical baseline support."""

from __future__ import annotations

from redwatch.config import RuleThresholdConfig
from redwatch.core.models import Finding
from redwatch.intelligence.rules import RuleContext, RuleRegistry


def detect_anomalies(
    context: RuleContext,
    *,
    registry: RuleRegistry,
    rule_configs: dict[str, RuleThresholdConfig],
) -> list[Finding]:
    """Run all enabled intelligence rules over observed telemetry and optional baselines."""
    return registry.evaluate_all(context, rule_configs)
