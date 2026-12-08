"""Optional AWS Glue & Apache Iceberg configuration helpers (decoupled from Redshift core)."""

from __future__ import annotations

from pydantic import BaseModel, Field


class GlueIcebergConfig(BaseModel):
    """Configuration for AWS Glue 4.0+ native Apache Iceberg jobs."""

    catalog_name: str = Field(
        default="glue_catalog", min_length=1, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$"
    )
    database_name: str = Field(
        default="redwatch_iceberg_db", min_length=1, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$"
    )
    table_name: str = Field(
        default="redshift_metrics_iceberg", min_length=1, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$"
    )
    warehouse_s3_uri: str = Field(
        default="s3://your-redwatch-lakehouse-bucket/iceberg-warehouse/",
        pattern=r"^s3://[^\s'\"]+$",
    )
    glue_version: str = Field(default="4.0")

    def build_spark_conf(self) -> dict[str, str]:
        """Return Spark configuration properties for Glue native Iceberg catalog."""
        cat = self.catalog_name
        return {
            "spark.sql.extensions": (
                "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions"
            ),
            f"spark.sql.catalog.{cat}": "org.apache.iceberg.spark.SparkCatalog",
            f"spark.sql.catalog.{cat}.warehouse": self.warehouse_s3_uri,
            f"spark.sql.catalog.{cat}.catalog-impl": (
                "org.apache.iceberg.aws.glue.GlueCatalog"
            ),
            f"spark.sql.catalog.{cat}.io-impl": "org.apache.iceberg.aws.s3.S3FileIO",
        }

    def build_glue_job_arguments(self) -> dict[str, str]:
        """Return AWS Glue job default arguments enabling bundled Iceberg runtime."""
        spark_conf_flags = " ".join(
            f"--conf {k}={v}" for k, v in self.build_spark_conf().items()
        )
        return {
            "--datalake-formats": "iceberg",
            "--conf": spark_conf_flags.removeprefix("--conf "),
            "--ICEBERG_CATALOG": self.catalog_name,
            "--ICEBERG_DATABASE": self.database_name,
            "--ICEBERG_TABLE": self.table_name,
            "--WAREHOUSE_PATH": self.warehouse_s3_uri,
        }
