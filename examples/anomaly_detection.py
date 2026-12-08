"""Rule configuration and full anomaly detection example."""

from redwatch import RedshiftWatch

if __name__ == "__main__":
    with RedshiftWatch(
        cluster_identifier="production-cluster",
        database="analytics",
        db_user="redwatch_monitor",
        region="ap-south-1",
    ) as rw:
        rw.configure_rules(
            {
                "slow_query": {"enabled": True, "threshold_seconds": 120},
                "high_cpu": {"enabled": True, "threshold_percent": 85},
            }
        )
        report = rw.detect_anomalies(hours=24)
        print(report.summary)
        print("Health:", report.health_score)
        print("Root causes:", report.root_causes)
