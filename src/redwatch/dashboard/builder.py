"""CloudWatch Dashboard (RedWatch-Redshift-360) generator."""

from __future__ import annotations

import json
from typing import Any

from redwatch.config.schema import RedWatchConfig
from redwatch.types import RedshiftDeploymentType


def _disabled_widget(
    *,
    title: str,
    collector_name: str,
    x: int,
    y: int,
    width: int = 12,
    height: int = 6,
) -> dict[str, Any]:
    return {
        "type": "text",
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "properties": {
            "markdown": (
                f"### {title}\n\n"
                f"> **Data Unavailable:** Collector `{collector_name}` is disabled in "
                "RedWatch configuration. Enable it and redeploy to populate this panel."
            )
        },
    }


def _metric_widget(
    *,
    title: str,
    metrics: list[list[Any]],
    region: str,
    x: int,
    y: int,
    width: int = 12,
    height: int = 6,
    view: str = "timeSeries",
    stat: str = "Average",
    period: int = 300,
    y_label: str = "",
) -> dict[str, Any]:
    props: dict[str, Any] = {
        "metrics": metrics,
        "view": view,
        "stacked": False,
        "region": region,
        "stat": stat,
        "period": period,
        "title": title,
    }
    if y_label:
        props["yAxis"] = {"left": {"label": y_label}}
    return {
        "type": "metric",
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "properties": props,
    }


def _log_insights_widget(
    *,
    title: str,
    log_group: str,
    query: str,
    region: str,
    x: int,
    y: int,
    width: int = 24,
    height: int = 6,
) -> dict[str, Any]:
    safe_log_group = log_group.replace("'", "")
    return {
        "type": "log",
        "x": x,
        "y": y,
        "width": width,
        "height": height,
        "properties": {
            "query": f"SOURCE '{safe_log_group}' | {query}",
            "region": region,
            "stacked": False,
            "title": title,
            "view": "table",
        },
    }


def build_cloudwatch_dashboard(config: RedWatchConfig) -> dict[str, Any]:
    """Build the multi-section RedWatch-Redshift-360 CloudWatch dashboard definition."""
    region = config.aws.region
    ns = config.exporters.cloudwatch.namespace
    log_group = config.exporters.cloudwatch.log_group_name
    cluster_id = config.redshift.target_id
    env = config.project.environment
    db = config.redshift.database

    def _dims(collector: str) -> list[str]:
        return [
            "ClusterId",
            cluster_id,
            "Environment",
            env,
            "Database",
            db,
            "Collector",
            collector,
        ]

    widgets: list[dict[str, Any]] = []
    y = 0

    # 1. Cluster / Workgroup Overview
    widgets.append(
        {
            "type": "text",
            "x": 0,
            "y": y,
            "width": 24,
            "height": 3,
            "properties": {
                "markdown": (
                    f"# RedWatch-Redshift-360 — `{cluster_id}` ({config.redshift.type.value})\n"
                    f"**Environment:** `{env}` | **Database:** `{db}` | "
                    f"**Region:** `{region}` | **Namespace:** `{ns}` | "
                    f"**Log Group:** `{log_group}`"
                )
            },
        }
    )
    y += 3

    # 2. CPU / Compute & 3. Storage, Connections & Sessions
    if config.collectors.cluster_health.enabled:
        if config.redshift.type == RedshiftDeploymentType.PROVISIONED:
            cpu_metrics: list[list[Any]] = [
                ["AWS/Redshift", "CPUUtilization", "ClusterIdentifier", cluster_id],
                [ns, "cpu_utilization_pct", *_dims("cluster_health")],
            ]
            storage_metrics: list[list[Any]] = [
                ["AWS/Redshift", "PercentageDiskSpaceUsed", "ClusterIdentifier", cluster_id],
                [ns, "storage_utilization_pct", *_dims("cluster_health")],
                [ns, "database_connections", *_dims("cluster_health")],
                [ns, "active_sessions", *_dims("cluster_health")],
                [ns, "cluster_health_status", *_dims("cluster_health")],
            ]
            cpu_title = "2. CPU Utilization (%)"
            cpu_label = "Percent"
        else:
            cpu_metrics = [
                ["AWS/Redshift-Serverless", "ComputeCapacity", "Workgroup", cluster_id],
                [ns, "compute_capacity_rpus", *_dims("cluster_health")],
            ]
            storage_metrics = [
                [ns, "database_connections", *_dims("cluster_health")],
                [ns, "active_sessions", *_dims("cluster_health")],
                [ns, "serverless_queries_running", *_dims("cluster_health")],
                [ns, "serverless_queries_queued", *_dims("cluster_health")],
            ]
            cpu_title = "2. Serverless Compute Capacity (RPUs)"
            cpu_label = "RPUs"

        widgets.append(
            _metric_widget(
                title=cpu_title,
                metrics=cpu_metrics,
                region=region,
                x=0,
                y=y,
                width=12,
                y_label=cpu_label,
            )
        )
        widgets.append(
            _metric_widget(
                title="3. Storage, Connections & Active Sessions",
                metrics=storage_metrics,
                region=region,
                x=12,
                y=y,
                width=12,
            )
        )
    else:
        widgets.append(
            _disabled_widget(
                title="2. CPU / Compute Utilization",
                collector_name="cluster_health",
                x=0,
                y=y,
                width=12,
            )
        )
        widgets.append(
            _disabled_widget(
                title="3. Storage, Connections & Active Sessions",
                collector_name="cluster_health",
                x=12,
                y=y,
                width=12,
            )
        )
    y += 6

    # 4. Schema Storage Analytics & 5. Largest Tables
    if config.collectors.storage.enabled:
        widgets.append(
            _metric_widget(
                title="4. Schema Storage Analytics (GB)",
                metrics=[
                    [
                        {
                            "expression": (
                                f"SEARCH('{{{ns},ClusterId,Environment,Database,Collector,Schema}} "
                                f"MetricName=\"schema_storage_gb\" ClusterId=\"{cluster_id}\"', "
                                "'Average', 3600)"
                            ),
                            "id": "e1",
                        }
                    ]
                ],
                region=region,
                x=0,
                y=y,
                width=12,
                period=3600,
                y_label="GB",
            )
        )
        widgets.append(
            _log_insights_widget(
                title="5. Largest Tables (Top Storage GB)",
                log_group=log_group,
                query=(
                    "fields @timestamp, metadata.schema as schema, "
                    "metadata.table as table_name, "
                    "metric_value as size_gb, metadata.row_count as rows "
                    '| filter metric_name = "table_storage_gb" '
                    "| sort metric_value desc | limit 25"
                ),
                region=region,
                x=12,
                y=y,
                width=12,
            )
        )
    else:
        widgets.append(
            _disabled_widget(
                title="4. Schema Storage Analytics", collector_name="storage", x=0, y=y, width=12
            )
        )
        widgets.append(
            _disabled_widget(
                title="5. Largest Tables", collector_name="storage", x=12, y=y, width=12
            )
        )
    y += 6

    # 6. Storage Growth & Total Capacity & 7. Table Health
    if config.collectors.storage.enabled:
        widgets.append(
            _metric_widget(
                title="6. Storage Growth & Total Capacity",
                metrics=[
                    [ns, "total_storage_gb", *_dims("storage")],
                    [ns, "storage_growth_pct", *_dims("storage")],
                    [ns, "table_count", *_dims("storage")],
                ],
                region=region,
                x=0,
                y=y,
                width=12,
                period=3600,
            )
        )
    else:
        widgets.append(
            _disabled_widget(
                title="6. Storage Growth & Total Capacity",
                collector_name="storage",
                x=0,
                y=y,
                width=12,
            )
        )

    if config.collectors.table_health.enabled:
        widgets.append(
            _metric_widget(
                title="7. Table Health (Vacuum / Analyze / Skew)",
                metrics=[
                    [ns, "tables_needing_vacuum_count", *_dims("table_health")],
                    [ns, "tables_needing_analyze_count", *_dims("table_health")],
                    [ns, "max_table_unsorted_pct", *_dims("table_health")],
                    [ns, "max_table_skew_rows", *_dims("table_health")],
                ],
                region=region,
                x=12,
                y=y,
                width=12,
                period=3600,
            )
        )
    else:
        widgets.append(
            _disabled_widget(
                title="7. Table Health", collector_name="table_health", x=12, y=y, width=12
            )
        )
    y += 6

    # 8. Query Latency Percentiles, 9. Queue Wait, 10. Top 30 Slowest Queries
    if config.collectors.query_performance.enabled:
        widgets.append(
            _metric_widget(
                title="8. Query Duration Percentiles (Avg / P50 / P95 / Max)",
                metrics=[
                    [ns, "query_duration_seconds_avg", *_dims("query_performance")],
                    [ns, "query_duration_seconds_p50", *_dims("query_performance")],
                    [ns, "query_duration_seconds_p95", *_dims("query_performance")],
                    [ns, "query_duration_seconds_max", *_dims("query_performance")],
                ],
                region=region,
                x=0,
                y=y,
                width=12,
                period=900,
                y_label="Seconds",
            )
        )
        widgets.append(
            _metric_widget(
                title="9. Query Queue Wait & Analyzed Count",
                metrics=[
                    [ns, "query_queue_seconds_avg", *_dims("query_performance")],
                    [ns, "query_queue_seconds_p95", *_dims("query_performance")],
                    [ns, "query_queue_seconds_max", *_dims("query_performance")],
                    [ns, "slow_queries_analyzed", *_dims("query_performance")],
                ],
                region=region,
                x=12,
                y=y,
                width=12,
                period=900,
            )
        )
        y += 6
        widgets.append(
            _log_insights_widget(
                title="10. Top 30 Slowest Queries (Logs Insights)",
                log_group=log_group,
                query=(
                    "fields @timestamp, metadata.query_id as query_id, "
                    "metadata.user_id as user_id, metadata.query_type as query_type, "
                    "metadata.status as status, metric_value as execution_seconds, "
                    "metadata.queue_seconds as queue_seconds, "
                    "metadata.returned_rows as returned_rows, "
                    "metadata.query_text as query_text "
                    '| filter metric_name = "query_duration_seconds" '
                    "| sort metric_value desc | limit 30"
                ),
                region=region,
                x=0,
                y=y,
                width=24,
                height=7,
            )
        )
        y += 7
    else:
        widgets.append(
            _disabled_widget(
                title="8. Query Duration Percentiles",
                collector_name="query_performance",
                x=0,
                y=y,
                width=12,
            )
        )
        widgets.append(
            _disabled_widget(
                title="9. Top 30 Slowest Queries",
                collector_name="query_performance",
                x=12,
                y=y,
                width=12,
            )
        )
        y += 6

    # 11. Query Resource Consumption & 12. Disk Spill Analysis
    if config.collectors.query_resource.enabled:
        widgets.append(
            _metric_widget(
                title="11. Query Resource Consumption (Scan MB)",
                metrics=[
                    [ns, "total_scan_mb", *_dims("query_resource")],
                    [ns, "query_scan_mb_p95", *_dims("query_resource")],
                    [ns, "query_scan_mb_max", *_dims("query_resource")],
                ],
                region=region,
                x=0,
                y=y,
                width=12,
                y_label="MB",
            )
        )
        widgets.append(
            _metric_widget(
                title="12. Disk Spill Analysis (MB & Spilling Query Count)",
                metrics=[
                    [ns, "total_disk_spill_mb", *_dims("query_resource")],
                    [ns, "query_disk_spill_mb_p95", *_dims("query_resource")],
                    [ns, "disk_spill_queries_count", *_dims("query_resource")],
                ],
                region=region,
                x=12,
                y=y,
                width=12,
            )
        )
    else:
        widgets.append(
            _disabled_widget(
                title="11. Query Resource Consumption",
                collector_name="query_resource",
                x=0,
                y=y,
                width=12,
            )
        )
        widgets.append(
            _disabled_widget(
                title="12. Disk Spill Analysis",
                collector_name="query_resource",
                x=12,
                y=y,
                width=12,
            )
        )
    y += 6

    # 13. Workload and Concurrency & 14. Failed Queries
    if config.collectors.workload.enabled:
        widgets.append(
            _metric_widget(
                title="13. Workload and Concurrency",
                metrics=[
                    [ns, "active_queries_count", *_dims("workload")],
                    [ns, "queued_queries_count", *_dims("workload")],
                    [ns, "completed_queries_count", *_dims("workload")],
                    [ns, "total_queries_count", *_dims("workload")],
                    [ns, "query_throughput_per_min", *_dims("workload")],
                    [ns, "avg_queue_seconds", *_dims("workload")],
                ],
                region=region,
                x=0,
                y=y,
                width=12,
            )
        )
        widgets.append(
            _metric_widget(
                title="14. Failed & Cancelled Queries",
                metrics=[
                    [ns, "failed_queries_count", *_dims("workload")],
                    [ns, "cancelled_queries_count", *_dims("workload")],
                    [ns, "query_failure_rate_pct", *_dims("workload")],
                ],
                region=region,
                x=12,
                y=y,
                width=12,
            )
        )
    else:
        widgets.append(
            _disabled_widget(
                title="13. Workload and Concurrency", collector_name="workload", x=0, y=y, width=12
            )
        )
        widgets.append(
            _disabled_widget(
                title="14. Failed Queries", collector_name="workload", x=12, y=y, width=12
            )
        )
    y += 6

    # 15. Table Maintenance Candidates & 16. Recent Threshold Violations (Logs Insights)
    if config.collectors.table_health.enabled:
        widgets.append(
            _log_insights_widget(
                title="15. Table Maintenance Candidates (Logs Insights)",
                log_group=log_group,
                query=(
                    "fields @timestamp, metadata.schema as schema, "
                    "metadata.table as table_name, metric_name, metric_value, "
                    "metadata.diststyle as diststyle, metadata.sortkey1 as sortkey1 "
                    '| filter metric_name in ["table_unsorted_pct", "table_stats_off_pct"] '
                    "| sort metric_value desc | limit 25"
                ),
                region=region,
                x=0,
                y=y,
                width=12,
            )
        )
    else:
        widgets.append(
            _disabled_widget(
                title="15. Table Maintenance Candidates",
                collector_name="table_health",
                x=0,
                y=y,
                width=12,
            )
        )

    widgets.append(
        _log_insights_widget(
            title="16. Recent Threshold Violations (Logs Insights)",
            log_group=log_group,
            query=(
                "fields @timestamp, severity, collector, metric_name, "
                "actual_value, threshold_value, message "
                '| filter event_type = "threshold_violation" '
                "| sort @timestamp desc | limit 25"
            ),
            region=region,
            x=12,
            y=y,
            width=12,
        )
    )
    y += 6

    # 17. Executive, Data Engineering & FinOps KPIs
    if config.collectors.kpi.enabled:
        enabled_set = {k.strip() for k in config.collectors.kpi.enabled_kpis if k.strip()}
        use_all = not enabled_set or "all" in {k.lower() for k in enabled_set}

        def _kpi_metrics(names: list[str]) -> list[list[Any]]:
            chosen = [n for n in names if use_all or n in enabled_set]
            return [[ns, name, *_dims("kpi")] for name in (chosen or names)]

        exec_kpis = _kpi_metrics(
            [
                "query_sla_compliance_pct",
                "query_success_rate_pct",
                "etl_failure_rate_pct",
                "queue_wait_ratio_pct",
                "spill_query_ratio_pct",
            ]
        )
        finops_kpis = _kpi_metrics(
            [
                "etl_pipeline_queries_count",
                "bi_select_queries_count",
                "zero_row_heavy_scan_queries_count",
                "wasted_scan_gb",
                "estimated_query_scan_cost_usd",
                "active_distinct_users_count",
            ]
        )
        for custom in config.collectors.kpi.custom_kpis:
            finops_kpis.append([ns, custom.name, *_dims("kpi")])

        widgets.append(
            _metric_widget(
                title="17. VP & Data Engineering Reliability KPIs (%)",
                metrics=exec_kpis,
                region=region,
                x=0,
                y=y,
                width=12,
                period=900,
                y_label="Percent",
            )
        )
        widgets.append(
            _metric_widget(
                title="18. Pipeline, FinOps & Custom KPIs",
                metrics=finops_kpis,
                region=region,
                x=12,
                y=y,
                width=12,
                period=900,
            )
        )
    else:
        widgets.append(
            _disabled_widget(
                title="17. VP & Data Engineering Reliability KPIs",
                collector_name="kpi",
                x=0,
                y=y,
                width=12,
            )
        )
        widgets.append(
            _disabled_widget(
                title="18. Pipeline, FinOps & Custom KPIs",
                collector_name="kpi",
                x=12,
                y=y,
                width=12,
            )
        )
    y += 6

    # 19. Monitoring Collector Health
    enabled_collectors = config.collectors.enabled_names()
    health_metrics: list[list[Any]] = []
    for cname in enabled_collectors:
        health_metrics.append([ns, "collector_health", *_dims(cname)])
    widgets.append(
        _metric_widget(
            title="19. Monitoring Collector Health (1 = Healthy, 0 = Failed)",
            metrics=health_metrics or [[ns, "collector_health"]],
            region=region,
            x=0,
            y=y,
            width=24,
            period=300,
            stat="Minimum",
            y_label="Status",
        )
    )

    return {"widgets": widgets}


def render_cloudwatch_dashboard_json(config: RedWatchConfig) -> str:
    """Serialize the CloudWatch dashboard body to formatted JSON."""
    return json.dumps(build_cloudwatch_dashboard(config), indent=2)
