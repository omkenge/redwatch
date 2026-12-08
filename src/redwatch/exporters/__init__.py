"""Exporter plugin package and default ExporterRegistry."""

from __future__ import annotations

from redwatch.core.registry import ExporterRegistry
from redwatch.exporters.cloudwatch import CloudWatchExporter
from redwatch.exporters.prometheus import PrometheusExporter
from redwatch.exporters.s3 import S3Exporter, records_to_parquet_bytes


def create_default_exporter_registry() -> ExporterRegistry:
    """Create an ExporterRegistry pre-populated with CloudWatch, S3, and Prometheus."""
    registry = ExporterRegistry()
    registry.register("cloudwatch", CloudWatchExporter)
    registry.register("s3", S3Exporter)
    registry.register("prometheus", PrometheusExporter)
    return registry


__all__ = [
    "CloudWatchExporter",
    "PrometheusExporter",
    "S3Exporter",
    "create_default_exporter_registry",
    "records_to_parquet_bytes",
]
