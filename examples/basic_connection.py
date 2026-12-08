"""Basic connection and capability probe example."""

from redwatch import RedshiftWatch

if __name__ == "__main__":
    with RedshiftWatch(
        cluster_identifier="production-cluster",
        database="analytics",
        db_user="redwatch_monitor",
        region="ap-south-1",
        auth="iam",
    ) as rw:
        print("Connected:", rw.test_connection())
        print("Cluster:", rw.get_cluster_info())
        print("Capabilities:", rw.get_capabilities(probe_permissions=False))
