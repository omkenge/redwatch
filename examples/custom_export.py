"""Exporting Redwatch findings and telemetry to JSON, Parquet, or DataFrame."""

from redwatch import RedshiftWatch, export_json, export_parquet

if __name__ == "__main__":
    with RedshiftWatch(
        cluster_identifier="production-cluster",
        database="analytics",
        db_user="redwatch_monitor",
        region="ap-south-1",
    ) as rw:
        report = rw.detect_anomalies(hours=24)
        export_json(report, path="out/redwatch_report.json")
        if report.findings:
            export_parquet(report.findings, path="out/redwatch_findings.parquet")
