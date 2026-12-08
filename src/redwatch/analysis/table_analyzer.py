"""One-call deep table health analyzer."""

from __future__ import annotations

from typing import Any

from redwatch.analysis.root_cause import correlate_root_causes
from redwatch.collectors.tables import TableCollector
from redwatch.config import RedwatchConfig
from redwatch.core.results import TableInspectionResult
from redwatch.exceptions import PermissionError, QueryExecutionError, UnsupportedCapabilityError
from redwatch.history.base import HistoryStore
from redwatch.intelligence import (
    RuleContext,
    RuleRegistry,
    compute_health_score,
    detect_anomalies,
    extract_recommendations,
)


class TableAnalyzer:
    """Performs basic, standard, or deep one-call inspection of a Redshift table."""

    def __init__(
        self,
        tables: TableCollector,
        config: RedwatchConfig,
        rules: RuleRegistry,
        history: HistoryStore | None = None,
    ) -> None:
        self._tables = tables
        self._config = config
        self._rules = rules
        self._history = history

    def inspect_table(
        self,
        schema: str,
        table: str,
        *,
        depth: str = "deep",
    ) -> TableInspectionResult:
        """Inspect table size, skew, sort status, columns, and optional historical growth."""
        info = self._tables.get_table_size(schema, table)
        if info is None:
            raise QueryExecutionError(f"Table '{schema}.{table}' not found in SVV_TABLE_INFO")

        fq = f"{info.schema_name}.{info.table_name}"
        prev_sizes: dict[str, float] = {}
        if self._history is not None:
            prev = self._history.get_previous_table_size(fq, current_size_mb=info.size_mb)
            if prev is not None:
                prev_sizes[fq] = prev

        evidence: dict[str, Any] = {
            "diststyle": info.diststyle,
            "sortkey1": info.sortkey1,
        }
        if depth in {"standard", "deep"}:
            try:
                columns = self._tables.get_table_columns(schema, table)
                evidence["column_count"] = len(columns)
            except (PermissionError, UnsupportedCapabilityError) as exc:
                evidence["columns_unavailable"] = str(exc)
        if depth == "deep":
            try:
                skew = self._tables.get_table_skew(schema, table)
                if skew is not None:
                    evidence["slice_skew_ratio"] = skew.slice_skew_ratio
                    evidence["min_slice_mb"] = skew.min_slice_mb
                    evidence["max_slice_mb"] = skew.max_slice_mb
            except (PermissionError, UnsupportedCapabilityError) as exc:
                evidence["slice_skew_unavailable"] = str(exc)

        ctx = RuleContext(tables=[info], table_previous_sizes_mb=prev_sizes)
        findings = detect_anomalies(ctx, registry=self._rules, rule_configs=self._config.rules)
        metrics: dict[str, Any] = {
            "size_mb": info.size_mb,
            "row_count": info.row_count,
            "pct_used": info.pct_used,
            "unsorted_pct": info.unsorted_pct,
            "stats_off_pct": info.stats_off_pct,
            "skew_rows": info.skew_rows,
        }
        recs = extract_recommendations(findings)
        health = compute_health_score(findings)
        root_causes = correlate_root_causes(findings, metrics=metrics)

        summary = (
            f"Table {fq}: {info.size_mb:.1f} MB, {info.row_count} rows, "
            f"diststyle={info.diststyle}, findings={len(findings)}."
        )
        return TableInspectionResult(
            summary=summary,
            metrics=metrics,
            findings=findings,
            recommendations=recs,
            evidence=evidence,
            health_score=health,
            root_causes=root_causes,
            schema_name=info.schema_name,
            table_name=info.table_name,
            depth=depth,
            table_info=info,
        )
