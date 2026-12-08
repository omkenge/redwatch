"""Historical SQLite tracking and query baseline comparison example."""

from redwatch import RedshiftWatch

if __name__ == "__main__":
    with RedshiftWatch(
        cluster_identifier="production-cluster",
        database="analytics",
        db_user="redwatch_monitor",
        region="ap-south-1",
        history_store="sqlite:///redshift_history.db",
    ) as rw:
        written = rw.record_snapshot(hours=24)
        print("Recorded observations:", written)
        print("Storage trends:", rw.get_storage_trends(hours=168))
        print(
            "Query comparison:",
            rw.compare_query_performance(12345, current_window="24h", baseline_window="7d"),
        )
