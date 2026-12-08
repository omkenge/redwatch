"""Simple Python SDK entrypoint for extracting Redshift KPIs and metadata."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from redwatch.connector import RedshiftDataApiConnector
from redwatch.errors import ConfigurationError
from redwatch.kpis import compute_kpis, list_kpis
from redwatch.models import (
    AuthMode,
    KpiResult,
    MetricUnit,
    QueryResourceInfo,
    RedshiftDeploymentType,
    RedshiftTarget,
    SlowQueryInfo,
    StorageMetadata,
    TableHealthInfo,
    TableStorageInfo,
    WorkloadSummary,
)
from redwatch.redaction import redact_query_text
from redwatch.sql_guard import load_sql, validate_read_only_sql


class RedWatchClient:
    """Simple Python SDK for extracting Amazon Redshift KPIs and metadata via Data API."""

    def __init__(
        self,
        target: RedshiftTarget,
        *,
        client: Any | None = None,
        profile: str | None = None,
        sql_dir: str | Path | None = None,
    ) -> None:
        self._target = target
        self._sql_dir = sql_dir
        self._connector = RedshiftDataApiConnector(target, client=client, profile=profile)

    @classmethod
    def provisioned(
        cls,
        *,
        cluster_identifier: str,
        database: str = "dev",
        db_user: str | None = "redwatch_monitor",
        secret_arn: str | None = None,
        region: str = "us-east-1",
        profile: str | None = None,
        query_timeout_seconds: float = 60.0,
        sql_dir: str | Path | None = None,
        client: Any | None = None,
    ) -> RedWatchClient:
        """Create a client for an Amazon Redshift Provisioned cluster."""
        auth = AuthMode.SECRETS_MANAGER if secret_arn else AuthMode.IAM
        target = RedshiftTarget(
            deployment_type=RedshiftDeploymentType.PROVISIONED,
            region=region,
            database=database,
            cluster_identifier=cluster_identifier,
            authentication=auth,
            db_user=None if secret_arn else db_user,
            secret_arn=secret_arn,
            query_timeout_seconds=query_timeout_seconds,
        )
        return cls(target, client=client, profile=profile, sql_dir=sql_dir)

    @classmethod
    def serverless(
        cls,
        *,
        workgroup_name: str,
        database: str = "dev",
        secret_arn: str | None = None,
        region: str = "us-east-1",
        profile: str | None = None,
        query_timeout_seconds: float = 60.0,
        sql_dir: str | Path | None = None,
        client: Any | None = None,
    ) -> RedWatchClient:
        """Create a client for an Amazon Redshift Serverless workgroup."""
        auth = AuthMode.SECRETS_MANAGER if secret_arn else AuthMode.IAM
        target = RedshiftTarget(
            deployment_type=RedshiftDeploymentType.SERVERLESS,
            region=region,
            database=database,
            workgroup_name=workgroup_name,
            authentication=auth,
            secret_arn=secret_arn,
            query_timeout_seconds=query_timeout_seconds,
        )
        return cls(target, client=client, profile=profile, sql_dir=sql_dir)

    @staticmethod
    def available_kpis(*, audience: str | None = None) -> list[dict[str, Any]]:
        """List all built-in KPIs so developers can inspect names, units, and audiences."""
        return [
            {
                "name": k.name,
                "unit": k.unit.value,
                "audience": list(k.audience),
                "description": k.description,
            }
            for k in list_kpis(audience=audience)
        ]

    def ping(self) -> bool:
        """Verify Redshift Data API connectivity with a lightweight SELECT 1 probe."""
        res = self._connector.run_query("SELECT 1 AS ok", statement_name="redwatch-ping")
        return bool(res.rows)

    def get_kpis(
        self,
        names: Sequence[str] | None = None,
        *,
        audience: str | None = None,
        lookback_minutes: int = 60,
        sla_seconds: float = 30.0,
        high_scan_mb_threshold: float = 100.0,
        cost_per_tb_scanned_usd: float = 5.0,
    ) -> dict[str, KpiResult]:
        """Fetch all KPIs or any selected subset/audience for VP, Data Eng, DBA, and FinOps."""
        # Validate requested names before hitting Redshift.
        if names is not None:
            compute_kpis({}, names=names, audience=audience)

        sla_us = max(1, int(round(sla_seconds * 1_000_000)))
        high_scan_bytes = max(1, int(round(high_scan_mb_threshold * 1024 * 1024)))
        sql = load_sql(
            "kpi.sql",
            params={
                "lookback_minutes": max(1, int(lookback_minutes)),
                "sla_us": sla_us,
                "high_scan_bytes": high_scan_bytes,
            },
            sql_dir=self._sql_dir,
        )
        res = self._connector.run_query(sql, statement_name="redwatch-kpi")
        row = res.rows[0] if res.rows else {}
        return compute_kpis(
            row,
            names=names,
            audience=audience,
            cost_per_tb_scanned_usd=cost_per_tb_scanned_usd,
        )

    def get_kpi(
        self,
        name: str,
        *,
        lookback_minutes: int = 60,
        sla_seconds: float = 30.0,
        high_scan_mb_threshold: float = 100.0,
        cost_per_tb_scanned_usd: float = 5.0,
    ) -> KpiResult:
        """Fetch a single built-in KPI by name."""
        results = self.get_kpis(
            names=[name],
            lookback_minutes=lookback_minutes,
            sla_seconds=sla_seconds,
            high_scan_mb_threshold=high_scan_mb_threshold,
            cost_per_tb_scanned_usd=cost_per_tb_scanned_usd,
        )
        if name not in results:
            raise ConfigurationError(f"KPI '{name}' produced no result")
        return results[name]

    def run_custom_kpi(
        self,
        name: str,
        sql: str,
        *,
        unit: MetricUnit | str = MetricUnit.NONE,
        audience: str = "developer",
        description: str = "",
    ) -> KpiResult:
        """Run any developer-supplied read-only SQL query returning a scalar KPI value."""
        validate_read_only_sql(sql)
        res = self._connector.run_query(sql, statement_name=f"redwatch-custom-{name}")
        val = 0.0
        if res.rows:
            first_row = res.rows[0]
            if "kpi_value" in first_row:
                val = float(first_row["kpi_value"] or 0.0)
            elif first_row:
                val = float(next(iter(first_row.values())) or 0.0)
        resolved_unit = unit if isinstance(unit, MetricUnit) else MetricUnit(str(unit))
        return KpiResult(
            name=name,
            value=round(val, 4),
            unit=resolved_unit,
            audience=(audience,),
            description=description,
            source="custom",
        )

    def get_storage_metadata(self, *, top_n_tables: int = 25) -> StorageMetadata:
        """Extract cluster, schema, and top-N table storage metadata from svv_table_info."""
        fetch_limit = max(top_n_tables, 500)
        sql = load_sql("storage.sql", params={"limit": fetch_limit}, sql_dir=self._sql_dir)
        res = self._connector.run_query(sql, statement_name="redwatch-storage")

        total_mb = 0.0
        total_rows = 0
        schema_mb: dict[str, float] = defaultdict(float)
        tables: list[TableStorageInfo] = []

        for idx, row in enumerate(res.rows):
            size_mb = float(row.get("size_mb") or 0.0)
            row_count = int(row.get("row_count") or 0)
            schema_name = str(row.get("schema_name") or "public")
            total_mb += size_mb
            total_rows += row_count
            schema_mb[schema_name] += size_mb

            if idx < top_n_tables:
                tables.append(
                    TableStorageInfo(
                        database=str(row.get("database_name") or self._target.database),
                        schema_name=schema_name,
                        table_name=str(row.get("table_name") or "unknown"),
                        table_id=row.get("table_id"),
                        size_mb=size_mb,
                        size_gb=round(size_mb / 1024.0, 4),
                        row_count=row_count,
                        pct_used=float(row.get("pct_used") or 0.0),
                    )
                )

        return StorageMetadata(
            total_storage_gb=round(total_mb / 1024.0, 4),
            total_row_count=total_rows,
            table_count=len(res.rows),
            schema_storage_gb={k: round(v / 1024.0, 4) for k, v in sorted(schema_mb.items())},
            tables=tables,
        )

    def get_table_health(self, *, top_n_tables: int = 25) -> list[TableHealthInfo]:
        """Extract table maintenance metadata (unsorted %, stats_off, row skew)."""
        sql = load_sql(
            "table_health.sql", params={"limit": max(1, top_n_tables)}, sql_dir=self._sql_dir
        )
        res = self._connector.run_query(sql, statement_name="redwatch-table-health")
        items: list[TableHealthInfo] = []
        for row in res.rows:
            unsorted = float(row.get("unsorted_pct") or 0.0)
            stats_off = float(row.get("stats_off_pct") or 0.0)
            items.append(
                TableHealthInfo(
                    database=str(row.get("database_name") or self._target.database),
                    schema_name=str(row.get("schema_name") or "public"),
                    table_name=str(row.get("table_name") or "unknown"),
                    size_mb=float(row.get("size_mb") or 0.0),
                    unsorted_pct=unsorted,
                    stats_off_pct=stats_off,
                    skew_rows=float(row.get("skew_rows") or 0.0),
                    diststyle=str(row.get("diststyle") or "UNKNOWN"),
                    sortkey1=str(row.get("sortkey1") or "NONE"),
                    needs_vacuum=unsorted >= 20.0,
                    needs_analyze=stats_off >= 10.0,
                )
            )
        return items

    def get_slow_queries(
        self,
        *,
        top_n: int = 30,
        lookback_minutes: int = 60,
        redact_literals: bool = True,
    ) -> list[SlowQueryInfo]:
        """Extract top-N slowest queries from sys_query_history with SQL redaction."""
        sql = load_sql(
            "query_performance.sql",
            params={"top_n": max(1, top_n), "lookback_minutes": max(1, lookback_minutes)},
            sql_dir=self._sql_dir,
        )
        res = self._connector.run_query(sql, statement_name="redwatch-slow-queries")
        return [
            SlowQueryInfo(
                query_id=str(row.get("query_id") or ""),
                database_name=str(row.get("database_name") or self._target.database),
                user_id=row.get("user_id"),
                query_type=str(row.get("query_type") or "UNKNOWN"),
                status=str(row.get("status") or "unknown"),
                execution_seconds=round(float(row.get("execution_seconds") or 0.0), 4),
                queue_seconds=round(float(row.get("queue_seconds") or 0.0), 4),
                elapsed_seconds=round(float(row.get("elapsed_seconds") or 0.0), 4),
                returned_rows=int(row.get("returned_rows") or 0),
                returned_bytes=int(row.get("returned_bytes") or 0),
                query_text=redact_query_text(
                    str(row.get("query_text") or ""),
                    redact_literals=redact_literals,
                ),
            )
            for row in res.rows
        ]

    def get_query_resources(
        self,
        *,
        top_n: int = 30,
        lookback_minutes: int = 60,
    ) -> list[QueryResourceInfo]:
        """Extract per-query scan volume and disk spill metadata."""
        sql = load_sql(
            "query_resource.sql",
            params={"top_n": max(1, top_n), "lookback_minutes": max(1, lookback_minutes)},
            sql_dir=self._sql_dir,
        )
        res = self._connector.run_query(sql, statement_name="redwatch-query-resources")
        items: list[QueryResourceInfo] = []
        for row in res.rows:
            scan_mb = float(row.get("scan_bytes") or 0.0) / (1024.0 * 1024.0)
            spill_mb = float(row.get("spilled_local_blocks") or 0.0) + float(
                row.get("spilled_remote_blocks") or 0.0
            )
            items.append(
                QueryResourceInfo(
                    query_id=str(row.get("query_id") or ""),
                    database_name=str(row.get("database_name") or self._target.database),
                    user_id=row.get("user_id"),
                    query_type=str(row.get("query_type") or "UNKNOWN"),
                    status=str(row.get("status") or "unknown"),
                    scan_mb=round(scan_mb, 4),
                    spill_mb=round(spill_mb, 4),
                    blocks_read=float(row.get("blocks_read") or 0.0),
                    blocks_write=float(row.get("blocks_write") or 0.0),
                    is_diskbased=bool(int(row.get("is_diskbased") or 0)) or spill_mb > 0,
                )
            )
        return items

    def get_workload_summary(self, *, lookback_minutes: int = 15) -> WorkloadSummary:
        """Extract concurrency, queued, completed, failed, and throughput metadata."""
        lookback = max(1, int(lookback_minutes))
        sql = load_sql(
            "workload.sql",
            params={"lookback_minutes": lookback},
            sql_dir=self._sql_dir,
        )
        res = self._connector.run_query(sql, statement_name="redwatch-workload")
        row = res.rows[0] if res.rows else {}
        total = int(row.get("total_queries") or 0)
        failed = int(row.get("failed_queries") or 0)
        return WorkloadSummary(
            active_queries=int(row.get("active_queries") or 0),
            queued_queries=int(row.get("queued_queries") or 0),
            completed_queries=int(row.get("completed_queries") or 0),
            failed_queries=failed,
            cancelled_queries=int(row.get("cancelled_queries") or 0),
            total_queries=total,
            throughput_per_min=round(total / float(lookback), 4),
            failure_rate_pct=round((failed / total) * 100.0, 4) if total > 0 else 0.0,
            avg_queue_seconds=round(float(row.get("avg_queue_seconds") or 0.0), 4),
        )

    def get_active_sessions(self) -> int:
        """Return count of currently active Redshift sessions from sys_session_history."""
        sql = load_sql("cluster_health_probe.sql", sql_dir=self._sql_dir)
        res = self._connector.run_query(sql, statement_name="redwatch-active-sessions")
        if not res.rows:
            return 0
        return int(res.rows[0].get("active_sessions") or 0)
