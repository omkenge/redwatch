-- RedWatch Optional Apache Iceberg SQL Reference (AWS Glue 4.0 / Athena v3)
-- 1. Create Iceberg database in Glue Data Catalog
CREATE DATABASE IF NOT EXISTS redwatch_iceberg_db;

-- 2. Create Iceberg table partitioned by day and collector
CREATE TABLE IF NOT EXISTS glue_catalog.redwatch_iceberg_db.redshift_metrics_iceberg (
    cluster_id STRING,
    collector STRING,
    metric_name STRING,
    metric_value DOUBLE,
    recorded_at TIMESTAMP
)
USING iceberg
PARTITIONED BY (days(recorded_at), collector)
TBLPROPERTIES (
    'format-version' = '2',
    'write.parquet.compression-codec' = 'snappy'
);

-- 3. Insert sample RedWatch metric records
INSERT INTO glue_catalog.redwatch_iceberg_db.redshift_metrics_iceberg VALUES
    ('analytics-cluster', 'storage', 'total_storage_gb', 240.25, TIMESTAMP '2026-12-08 10:00:00'),
    ('analytics-cluster', 'cluster_health', 'cpu_utilization_pct', 54.3, TIMESTAMP '2026-12-08 10:00:00');

-- 4. Schema evolution: add environment column safely without rewriting old Parquet files
ALTER TABLE glue_catalog.redwatch_iceberg_db.redshift_metrics_iceberg
ADD COLUMN environment STRING;

-- 5. Inspect Iceberg snapshots and history
SELECT snapshot_id, committed_at, operation, summary
FROM glue_catalog.redwatch_iceberg_db.redshift_metrics_iceberg.snapshots
ORDER BY committed_at DESC;

-- 6. Time travel query (replace <snapshot_id> with an ID from .snapshots)
-- SELECT * FROM glue_catalog.redwatch_iceberg_db.redshift_metrics_iceberg VERSION AS OF <snapshot_id>;

-- 7. Table maintenance: compact small files and expire old snapshots
CALL glue_catalog.system.rewrite_data_files(
    table => 'redwatch_iceberg_db.redshift_metrics_iceberg'
);
CALL glue_catalog.system.expire_snapshots(
    table => 'redwatch_iceberg_db.redshift_metrics_iceberg',
    older_than => TIMESTAMP '2026-11-08 00:00:00',
    retain_last => 5
);
