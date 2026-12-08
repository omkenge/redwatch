"""Sample AWS Glue 4.0 PySpark job demonstrating native Apache Iceberg operations.

Designed to run inside AWS Glue with `--datalake-formats iceberg`.
Does NOT bundle conflicting Spark/Hadoop/Iceberg JARs; uses Glue's native Iceberg runtime.
"""

from __future__ import annotations

import re
import sys
from typing import Any

_SQL_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_S3_URI_RE = re.compile(r"^s3://[^\s'\"]+$")


def _validate_identifier(value: str, field_name: str) -> str:
    if not _SQL_IDENT_RE.match(value):
        raise ValueError(f"Invalid SQL identifier for {field_name}: {value!r}")
    return value


def build_iceberg_spark_session(
    *,
    app_name: str,
    catalog_name: str,
    warehouse_path: str,
) -> Any:
    """Create a SparkSession configured for AWS Glue Data Catalog + Apache Iceberg."""
    safe_catalog = _validate_identifier(catalog_name, "catalog_name")
    if not _S3_URI_RE.match(warehouse_path):
        raise ValueError(f"Invalid warehouse S3 URI: {warehouse_path!r}")

    from pyspark.sql import SparkSession

    return (
        SparkSession.builder.appName(app_name)
        .config(
            "spark.sql.extensions",
            "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions",
        )
        .config(f"spark.sql.catalog.{safe_catalog}", "org.apache.iceberg.spark.SparkCatalog")
        .config(f"spark.sql.catalog.{safe_catalog}.warehouse", warehouse_path)
        .config(
            f"spark.sql.catalog.{safe_catalog}.catalog-impl",
            "org.apache.iceberg.aws.glue.GlueCatalog",
        )
        .config(
            f"spark.sql.catalog.{safe_catalog}.io-impl",
            "org.apache.iceberg.aws.s3.S3FileIO",
        )
        .getOrCreate()
    )


def run_iceberg_lifecycle_demo(
    spark: Any,
    *,
    catalog_name: str,
    database_name: str,
    table_name: str,
) -> dict[str, Any]:
    """Execute Iceberg create, write, schema evolution, snapshot inspection, and maintenance."""
    safe_catalog = _validate_identifier(catalog_name, "catalog_name")
    safe_db = _validate_identifier(database_name, "database_name")
    safe_table = _validate_identifier(table_name, "table_name")
    fq_table = f"{safe_catalog}.{safe_db}.{safe_table}"

    spark.sql(f"CREATE NAMESPACE IF NOT EXISTS {safe_catalog}.{safe_db}")
    spark.sql(
        f"""
        CREATE TABLE IF NOT EXISTS {fq_table} (
            cluster_id STRING,
            collector STRING,
            metric_name STRING,
            metric_value DOUBLE,
            recorded_at TIMESTAMP
        )
        USING iceberg
        PARTITIONED BY (days(recorded_at), collector)
        """
    )

    # Insert initial snapshot
    spark.sql(
        f"""
        INSERT INTO {fq_table} VALUES
            ('analytics-cluster', 'storage', 'total_storage_gb', 120.5, current_timestamp()),
            ('analytics-cluster', 'cluster_health', 'cpu_utilization_pct', 42.1,
             current_timestamp())
        """
    )

    # Schema evolution: safely add environment column
    cols = {field.name for field in spark.table(fq_table).schema.fields}
    if "environment" not in cols:
        spark.sql(f"ALTER TABLE {fq_table} ADD COLUMN environment STRING")

    # Write second snapshot with evolved schema
    spark.sql(
        f"""
        INSERT INTO {fq_table} VALUES
            ('analytics-cluster', 'workload', 'active_queries_count', 6.0,
             current_timestamp(), 'production')
        """
    )

    snapshots = spark.sql(
        f"SELECT snapshot_id, committed_at, operation "
        f"FROM {fq_table}.snapshots ORDER BY committed_at"
    ).collect()

    snapshot_ids = [row["snapshot_id"] for row in snapshots]
    first_snapshot_count = 0
    if snapshot_ids:
        first_snapshot_count = spark.sql(
            f"SELECT COUNT(*) AS cnt FROM {fq_table} VERSION AS OF {snapshot_ids[0]}"
        ).collect()[0]["cnt"]

    # Table maintenance example (compact small files if needed)
    spark.sql(
        f"CALL {safe_catalog}.system.rewrite_data_files(table => '{safe_db}.{safe_table}')"
    )

    return {
        "table": fq_table,
        "snapshot_count": len(snapshot_ids),
        "first_snapshot_row_count": int(first_snapshot_count),
    }


def main(argv: list[str] | None = None) -> None:
    """AWS Glue entrypoint using awsglue.utils.getResolvedOptions when available."""
    args_list = argv if argv is not None else sys.argv
    from awsglue.utils import getResolvedOptions

    opts = getResolvedOptions(
        args_list,
        ["JOB_NAME", "ICEBERG_CATALOG", "ICEBERG_DATABASE", "ICEBERG_TABLE", "WAREHOUSE_PATH"],
    )
    spark = build_iceberg_spark_session(
        app_name=opts["JOB_NAME"],
        catalog_name=opts["ICEBERG_CATALOG"],
        warehouse_path=opts["WAREHOUSE_PATH"],
    )
    summary = run_iceberg_lifecycle_demo(
        spark,
        catalog_name=opts["ICEBERG_CATALOG"],
        database_name=opts["ICEBERG_DATABASE"],
        table_name=opts["ICEBERG_TABLE"],
    )
    print(f"RedWatch Glue/Iceberg demo completed: {summary}")


if __name__ == "__main__":
    main()
