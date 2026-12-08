"""Example: List databases, schemas, Spectrum external tables, and user workload consumption."""

from redwatch import RedshiftWatch

with RedshiftWatch(
    cluster_identifier="production-cluster",
    database="analytics",
    db_user="redwatch_monitor",
    region="ap-south-1",
) as rw:
    print("Databases:", [d.database_name for d in rw.catalog.databases()])
    print("Schemas:", rw.catalog.schemas(database="analytics"))
    print("External tables:", rw.catalog.external_tables(limit=50))

    for user_stat in rw.workload.by_user(hours=24, limit=10):
        print(
            f"user_id={user_stat.user_id} db={user_stat.database_name} "
            f"queries={user_stat.query_count} scanned_mb={user_stat.total_scanned_mb}"
        )
