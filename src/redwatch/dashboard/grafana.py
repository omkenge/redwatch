"""Optional Grafana dashboard JSON generator for RedWatch."""

from __future__ import annotations

import json
from typing import Any

from redwatch.config.schema import RedWatchConfig


def build_grafana_dashboard(config: RedWatchConfig) -> dict[str, Any]:
    """Generate a Grafana dashboard targeting RedWatch Prometheus / CloudWatch metrics."""
    prefix = config.exporters.prometheus.metric_prefix
    cluster_id = config.redshift.target_id

    def _panel(
        pid: int, title: str, metric: str, x: int, y: int, w: int = 12, h: int = 8
    ) -> dict[str, Any]:
        return {
            "id": pid,
            "type": "timeseries",
            "title": title,
            "gridPos": {"x": x, "y": y, "w": w, "h": h},
            "targets": [{"expr": f'{prefix}_{metric}{{cluster_id="{cluster_id}"}}', "refId": "A"}],
        }

    panels = [
        _panel(1, "CPU / Compute Utilization", "cpu_utilization_pct", 0, 0),
        _panel(2, "Storage Utilization (%)", "storage_utilization_pct", 12, 0),
        _panel(3, "Total Storage (GB)", "total_storage_gb", 0, 8),
        _panel(4, "Schema Storage (GB)", "schema_storage_gb", 12, 8),
        _panel(5, "Query Duration P95 (s)", "query_duration_seconds_p95", 0, 16),
        _panel(6, "Disk Spill (MB)", "total_disk_spill_mb", 12, 16),
        _panel(7, "Active & Queued Queries", "active_queries_count", 0, 24),
        _panel(8, "Failed Queries", "failed_queries_count", 12, 24),
        _panel(9, "VP Query SLA Compliance (%)", "query_sla_compliance_pct", 0, 32),
        _panel(10, "Wasted Scan (GB) & Queue Wait (%)", "wasted_scan_gb", 12, 32),
        _panel(11, "Collector Health", "collector_health", 0, 40, w=24),
    ]

    return {
        "title": config.dashboard.name,
        "uid": "redwatch-redshift-360",
        "schemaVersion": 39,
        "version": 1,
        "tags": ["redshift", "redwatch", "aws"],
        "panels": panels,
    }


def render_grafana_dashboard_json(config: RedWatchConfig) -> str:
    """Serialize Grafana dashboard JSON."""
    return json.dumps(build_grafana_dashboard(config), indent=2)
