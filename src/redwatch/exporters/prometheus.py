"""Prometheus metrics exporter for self-hosted / Docker RedWatch deployments."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from prometheus_client import CollectorRegistry, Gauge, generate_latest, start_http_server

from redwatch.config.schema import PrometheusExporterConfig
from redwatch.core.interfaces import BaseExporter
from redwatch.core.models import (
    ExportResult,
    HealthCheckResult,
    MetricRecord,
    RecordType,
    ThresholdViolation,
)
from redwatch.utils.errors import ExporterError

_METRIC_NAME_RE = re.compile(r"[^a-zA-Z0-9_:]")


class PrometheusExporter(BaseExporter):
    """Exports low-cardinality RedWatch metrics in Prometheus exposition format."""

    name = "prometheus"

    def __init__(self, *, config: PrometheusExporterConfig | None = None) -> None:
        self._config = config or PrometheusExporterConfig(enabled=True)
        self._registry = CollectorRegistry()
        self._gauges: dict[str, Gauge] = {}
        self._server_started = False

    @property
    def registry(self) -> CollectorRegistry:
        """Return the underlying Prometheus CollectorRegistry."""
        return self._registry

    def start_server(self) -> None:
        """Start the Prometheus HTTP scrape endpoint if not already running."""
        if not self._server_started:
            start_http_server(
                port=self._config.port,
                addr=self._config.bind_address,
                registry=self._registry,
            )
            self._server_started = True

    def _get_or_create_gauge(self, metric_name: str, unit_label: str) -> Gauge:
        safe_name = _METRIC_NAME_RE.sub("_", f"{self._config.metric_prefix}_{metric_name}")
        if safe_name not in self._gauges:
            self._gauges[safe_name] = Gauge(
                safe_name,
                f"RedWatch metric {metric_name} ({unit_label})",
                labelnames=["cluster_id", "environment", "database", "collector", "schema"],
                registry=self._registry,
            )
        return self._gauges[safe_name]

    def format_metrics(self) -> str:
        """Return Prometheus text exposition payload."""
        return generate_latest(self._registry).decode("utf-8")

    def export(
        self,
        records: Sequence[MetricRecord],
        *,
        violations: Sequence[ThresholdViolation] = (),
        metadata: dict[str, Any] | None = None,
    ) -> ExportResult:
        try:
            count = 0
            for rec in records:
                if rec.record_type != RecordType.METRIC:
                    continue
                gauge = self._get_or_create_gauge(rec.metric_name, rec.unit.value)
                gauge.labels(
                    cluster_id=rec.cluster_id,
                    environment=rec.dimensions.get("Environment", "production"),
                    database=rec.database,
                    collector=rec.collector,
                    schema=rec.dimensions.get("Schema", ""),
                ).set(float(rec.metric_value))
                count += 1
            return ExportResult(
                exporter=self.name,
                success=True,
                exported_count=count,
                details={"port": self._config.port, "bind_address": self._config.bind_address},
            )
        except Exception as exc:  # noqa: BLE001
            raise ExporterError(f"Prometheus export failed: {exc}") from exc

    def health_check(self) -> HealthCheckResult:
        return HealthCheckResult(
            component=f"exporter:{self.name}",
            healthy=True,
            message=f"Prometheus registry active ({len(self._gauges)} metrics)",
        )
