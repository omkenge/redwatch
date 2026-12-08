"""Shared base helpers for RedWatch collectors."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from redwatch.connectors.capabilities import get_capability
from redwatch.connectors.sql_loader import load_sql
from redwatch.core.interfaces import BaseCollector, CollectorContext, RedshiftConnector
from redwatch.core.models import MetricRecord, MetricUnit, RecordType
from redwatch.utils.errors import CollectorError


class SqlCollectorBase(BaseCollector):
    """Base class for collectors backed by Redshift Data API SQL files."""

    def __init__(
        self,
        connector: RedshiftConnector,
        *,
        sql_dir: str | Path | None = None,
    ) -> None:
        self._connector = connector
        self._sql_dir = sql_dir

    def validate(self, context: CollectorContext) -> None:
        if context.deployment_type not in self.supported_deployment_types:
            raise CollectorError(
                f"Collector '{self.name}' does not support deployment type "
                f"'{context.deployment_type.value}'"
            )
        cap = get_capability(self.name, context.deployment_type)
        if cap is None or not cap.sql_file:
            raise CollectorError(
                f"No SQL capability mapping found for '{self.name}' "
                f"({context.deployment_type.value})"
            )

    def _run_capability_sql(
        self,
        context: CollectorContext,
        *,
        params: dict[str, int] | None = None,
    ) -> list[dict[str, Any]]:
        cap = get_capability(self.name, context.deployment_type)
        if cap is None or not cap.sql_file:
            raise CollectorError(f"Missing SQL file capability for '{self.name}'")
        sql = load_sql(cap.sql_file, params=params, sql_dir=self._sql_dir)
        result = self._connector.run_query(
            sql,
            statement_name=f"redwatch-{self.name}",
            timeout_seconds=float(context.settings.get("query_timeout_seconds", 60.0)),
        )
        return result.rows

    @staticmethod
    def base_dimensions(context: CollectorContext, **extra: str) -> dict[str, str]:
        dims = {
            "ClusterId": context.cluster_id,
            "Environment": context.environment,
            "Database": context.database,
            "Collector": extra.pop("_collector", ""),
        }
        if not dims["Collector"]:
            dims.pop("Collector")
        dims.update(extra)
        return dims

    def make_record(
        self,
        context: CollectorContext,
        *,
        metric_name: str,
        metric_value: float,
        unit: MetricUnit,
        timestamp: datetime | None = None,
        extra_dimensions: dict[str, str] | None = None,
        metadata: dict[str, Any] | None = None,
        record_type: RecordType = RecordType.METRIC,
    ) -> MetricRecord:
        dims = {
            "ClusterId": context.cluster_id,
            "Environment": context.environment,
            "Database": context.database,
            "Collector": self.name,
        }
        if extra_dimensions:
            dims.update(extra_dimensions)
        return MetricRecord(
            deployment_type=context.deployment_type,
            account_id=context.account_id,
            region=context.region,
            cluster_id=context.cluster_id,
            database=context.database,
            collector=self.name,
            metric_name=metric_name,
            metric_value=metric_value,
            unit=unit,
            timestamp=timestamp or datetime.now(UTC),
            dimensions=dims,
            metadata=metadata or {},
            record_type=record_type,
        )
