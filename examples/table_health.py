"""One-call deep table health inspection example."""

from redwatch import RedshiftWatch

if __name__ == "__main__":
    with RedshiftWatch(
        cluster_identifier="production-cluster",
        database="analytics",
        db_user="redwatch_monitor",
        region="ap-south-1",
    ) as rw:
        report = rw.inspect_table("public", "orders", depth="deep")
        print(report.summary)
        print("Health score:", report.health_score)
        for finding in report.findings:
            print(f"[{finding.severity}] {finding.rule_id}: {finding.recommendation}")
