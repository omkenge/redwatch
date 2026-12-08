"""Optional Apache Iceberg metadata inspection helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class IcebergSnapshotSummary:
    """Lightweight metadata summary for an Iceberg table snapshot."""

    table_identifier: str
    snapshot_id: int
    operation: str
    added_records: int
    total_records: int
    total_data_files: int


def parse_snapshot_row(table_identifier: str, row: dict[str, Any]) -> IcebergSnapshotSummary:
    """Parse a row from `<catalog>.<db>.<table>.snapshots` into IcebergSnapshotSummary."""
    summary = row.get("summary") or {}
    return IcebergSnapshotSummary(
        table_identifier=table_identifier,
        snapshot_id=int(row["snapshot_id"]),
        operation=str(row.get("operation", "unknown")),
        added_records=int(summary.get("added-records", 0)),
        total_records=int(summary.get("total-records", 0)),
        total_data_files=int(summary.get("total-data-files", 0)),
    )
