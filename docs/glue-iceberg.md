# Optional AWS Glue & Apache Iceberg Integration

RedWatch provides an **optional, decoupled** starter bundle (`redwatch-glue-iceberg-<version>.zip`) for teams storing or analyzing observability tables in **Apache Iceberg** on AWS Glue Data Catalog and Amazon S3.

> RedWatch's core Amazon Redshift monitoring works without AWS Glue or Apache Iceberg.

## Key Runtime Principle

AWS Glue 4.0+ bundles a compatible Apache Iceberg runtime natively via `--datalake-formats iceberg`. Do **not** package a second Iceberg/Spark/Hadoop JAR ZIP unless you require a specific custom connector, as conflicting JARs cause `NoSuchMethodError` / `ClassCastException` failures.

## Catalog & Warehouse Settings

`GlueIcebergConfig` (`redwatch.integrations.glue`) configures:
- `--datalake-formats iceberg`
- `spark.sql.extensions=org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions`
- `spark.sql.catalog.glue_catalog=org.apache.iceberg.spark.SparkCatalog`
- `spark.sql.catalog.glue_catalog.catalog-impl=org.apache.iceberg.aws.glue.GlueCatalog`
- `spark.sql.catalog.glue_catalog.io-impl=org.apache.iceberg.aws.s3.S3FileIO`
- `spark.sql.catalog.glue_catalog.warehouse=s3://<bucket>/iceberg-warehouse/`

## Starter Package Contents (`redwatch-glue-iceberg-1.0.0.zip`)

- `scripts/iceberg_job.py`: Glue 4.0 PySpark script demonstrating table creation, snapshot inserts, schema evolution (`ALTER TABLE ADD COLUMN`), snapshot inspection (`.snapshots`), time travel (`VERSION AS OF`), and compaction (`rewrite_data_files`).
- `sql/examples.sql`: Equivalent Iceberg DDL/DML/maintenance SQL for Glue / Athena v3.
- `cloudformation/glue-iceberg.yaml`: Standalone CloudFormation template creating the Glue database, IAM role, and Glue 4.0 job.
- `config/glue-iceberg.example.yaml`: Sample settings file.

## Deployment Steps

1. Download and extract `redwatch-glue-iceberg-1.0.0.zip`.
2. Upload `scripts/iceberg_job.py` to your S3 bucket:
   ```bash
   aws s3 cp redwatch-glue-iceberg/scripts/iceberg_job.py s3://your-lakehouse-bucket/redwatch-glue-iceberg/scripts/iceberg_job.py
   ```
3. Deploy `cloudformation/glue-iceberg.yaml`:
   ```bash
   aws cloudformation deploy \
     --stack-name redwatch-glue-iceberg-dev \
     --template-file redwatch-glue-iceberg/cloudformation/glue-iceberg.yaml \
     --capabilities CAPABILITY_NAMED_IAM \
     --parameter-overrides \
       WarehouseBucketName=your-lakehouse-bucket \
       ScriptS3Location=s3://your-lakehouse-bucket/redwatch-glue-iceberg/scripts/iceberg_job.py \
       WarehouseS3Path=s3://your-lakehouse-bucket/iceberg-warehouse/
   ```
4. Start the sample job:
   ```bash
   aws glue start-job-run --job-name redwatch-dev-iceberg-sample
   ```
