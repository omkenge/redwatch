"""Cluster infrastructure metrics and health inspection example."""

from redwatch import RedshiftWatch

if __name__ == "__main__":
    with RedshiftWatch(
        cluster_identifier="production-cluster",
        database="analytics",
        db_user="redwatch_monitor",
        region="ap-south-1",
    ) as rw:
        metrics = rw.get_cluster_metrics(hours=24, period=300)
        print("CPU %:", metrics.cpu_utilization_pct)
        print("Disk %:", metrics.percentage_disk_space_used)
        print("Connections:", metrics.database_connections)
        print("Cluster inspection:", rw.inspect_cluster(hours=24).to_json())
