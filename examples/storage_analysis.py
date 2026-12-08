"""Storage utilization and largest-tables inspection example."""

from redwatch import RedshiftWatch

if __name__ == "__main__":
    with RedshiftWatch(
        cluster_identifier="production-cluster",
        database="analytics",
        db_user="redwatch_monitor",
        region="ap-south-1",
    ) as rw:
        summary = rw.get_storage_summary()
        print(f"Total storage: {summary.total_size_gb:.2f} GB across {summary.table_count} tables")
        for tbl in rw.get_largest_tables(limit=10):
            print(f"{tbl.schema_name}.{tbl.table_name}: {tbl.size_mb:.1f} MB")
