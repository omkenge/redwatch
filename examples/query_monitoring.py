"""Query history, running queries, failed queries, and expensive queries example."""

from redwatch import RedshiftWatch

if __name__ == "__main__":
    with RedshiftWatch(
        cluster_identifier="production-cluster",
        database="analytics",
        db_user="redwatch_monitor",
        region="ap-south-1",
    ) as rw:
        print("Recent queries:", len(rw.get_query_history(hours=24)))
        print("Failed queries:", len(rw.get_failed_queries(hours=24)))
        print("Running queries:", len(rw.get_running_queries()))
        for q in rw.get_expensive_queries(limit=10):
            print(q.query_id, q.execution_seconds, q.spill_mb, q.query_text[:80])
