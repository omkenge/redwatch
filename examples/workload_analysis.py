"""Workload management (WLM) and contention analysis example."""

from redwatch import RedshiftWatch

if __name__ == "__main__":
    with RedshiftWatch(
        cluster_identifier="production-cluster",
        database="analytics",
        db_user="redwatch_monitor",
        region="ap-south-1",
    ) as rw:
        analysis = rw.analyze_workload(hours=24)
        print(analysis.summary)
        print("Root causes:", analysis.root_causes)
        print("Queue stats:", rw.get_queue_statistics(hours=24))
