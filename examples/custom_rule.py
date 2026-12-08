"""Registering and running a custom intelligence rule example."""

from dataclasses import dataclass

from redwatch import Finding, RedshiftWatch, RuleContext, RuleThresholdConfig, Severity


@dataclass
class HighQueuedCountRule:
    rule_id: str = "HIGH_QUEUED_COUNT"
    rule_name: str = "High Queued Query Count"
    description: str = "Flags when more than N queries are currently queued."
    category: str = "workload"
    severity: Severity = Severity.HIGH

    def evaluate(self, context: RuleContext, config: RuleThresholdConfig) -> list[Finding]:
        limit = config.threshold_count or 10
        if context.workload and context.workload.queued_queries > limit:
            return [
                Finding(
                    rule_id=self.rule_id,
                    rule_name=self.rule_name,
                    category=self.category,
                    severity=self.severity,
                    title=f"{context.workload.queued_queries} queued queries",
                    description="Queued query count exceeded custom threshold.",
                    observed_value=context.workload.queued_queries,
                    threshold_value=limit,
                    recommendation="Inspect WLM concurrency slots.",
                )
            ]
        return []


if __name__ == "__main__":
    rw = RedshiftWatch(
        cluster_identifier="production-cluster",
        database="analytics",
        db_user="redwatch_monitor",
        region="ap-south-1",
    )
    rw.register_rule(HighQueuedCountRule())
    rw.configure_rules({"high_queued_count": {"enabled": True, "threshold_count": 5}})
