"""Optional Apache Iceberg integration package."""

from redwatch.integrations.iceberg.metadata import IcebergSnapshotSummary, parse_snapshot_row

__all__ = ["IcebergSnapshotSummary", "parse_snapshot_row"]
