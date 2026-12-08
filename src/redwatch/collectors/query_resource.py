"""QueryResourceCollector: collects scan volume, disk spill, and step resource usage."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from redwatch.collectors.base import SqlCollectorBase
from redwatch.core.interfaces import CollectorContext
from redwatch.core.models import MetricRecord, MetricUnit, RecordType


class QueryResourceCollector(SqlCollectorBase):
    """Collects query scan volume, disk spill blocks, and step CPU/duration stats."""

    name = "query_resource"
    version = "1.0.0"
    required_permissions = (
        "redshift-data:ExecuteStatement",
        "redshift-data:DescribeStatement",
        "redshift-data:GetStatementResult",
        "SQL: SELECT ON sys_query_history, sys_query_detail",
    )

    def collect(self, context: CollectorContext) -> list[dict[str, Any]]:
        top_n = int(context.settings.get("top_n", 30))
        lookback = int(context.settings.get("lookback_minutes", 60))
        return self._run_capability_sql(
            context,
            params={"top_n": top_n, "lookback_minutes": lookback},
        )

    def transform(
        self,
        raw_data: list[dict[str, Any]],
        context: CollectorContext,
    ) -> list[MetricRecord]:
        now = datetime.now(UTC)
        records: list[MetricRecord] = []
        total_scan_mb = 0.0
        total_spill_mb = 0.0
        disk_spill_count = 0

        for row in raw_data:
            query_id = str(row.get("query_id") or "")
            scan_bytes = float(row.get("scan_bytes") or 0.0)
            scan_mb = scan_bytes / (1024.0 * 1024.0)
            local_spill_blocks = float(row.get("spilled_local_blocks") or 0.0)
            remote_spill_blocks = float(row.get("spilled_remote_blocks") or 0.0)
            # In Redshift, spilled blocks represent 1 MB disk blocks
            spill_mb = local_spill_blocks + remote_spill_blocks
            blocks_read = float(row.get("blocks_read") or 0.0)
            is_diskbased = bool(int(row.get("is_diskbased") or 0)) or spill_mb > 0

            total_scan_mb += scan_mb
            total_spill_mb += spill_mb
            if is_diskbased:
                disk_spill_count += 1

            meta = {
                "query_id": query_id,
                "database_name": str(row.get("database_name") or context.database),
                "user_id": row.get("user_id"),
                "query_type": str(row.get("query_type") or "UNKNOWN"),
                "status": str(row.get("status") or "unknown"),
                "blocks_read": blocks_read,
                "blocks_write": float(row.get("blocks_write") or 0.0),
                "spilled_local_blocks": local_spill_blocks,
                "spilled_remote_blocks": remote_spill_blocks,
                "step_duration_us": float(row.get("step_duration_us") or 0.0),
                "is_diskbased": is_diskbased,
            }

            records.append(
                self.make_record(
                    context,
                    metric_name="query_scan_mb",
                    metric_value=round(scan_mb, 4),
                    unit=MetricUnit.MEGABYTES,
                    timestamp=now,
                    metadata=meta,
                    record_type=RecordType.DETAIL,
                )
            )
            records.append(
                self.make_record(
                    context,
                    metric_name="query_disk_spill_mb",
                    metric_value=round(spill_mb, 4),
                    unit=MetricUnit.MEGABYTES,
                    timestamp=now,
                    metadata=meta,
                    record_type=RecordType.DETAIL,
                )
            )

        records.extend(
            [
                self.make_record(
                    context,
                    metric_name="total_scan_mb",
                    metric_value=round(total_scan_mb, 4),
                    unit=MetricUnit.MEGABYTES,
                    timestamp=now,
                    record_type=RecordType.METRIC,
                ),
                self.make_record(
                    context,
                    metric_name="total_disk_spill_mb",
                    metric_value=round(total_spill_mb, 4),
                    unit=MetricUnit.MEGABYTES,
                    timestamp=now,
                    record_type=RecordType.METRIC,
                ),
                self.make_record(
                    context,
                    metric_name="disk_spill_queries_count",
                    metric_value=float(disk_spill_count),
                    unit=MetricUnit.COUNT,
                    timestamp=now,
                    record_type=RecordType.METRIC,
                ),
            ]
        )
        return records
