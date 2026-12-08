locals {
  log_group_name   = "/redwatch/${var.environment}/redshift/details"
  is_provisioned   = var.redshift_deployment_type == "provisioned"
  native_namespace = local.is_provisioned ? "AWS/Redshift" : "AWS/Redshift-Serverless"
  native_metric    = local.is_provisioned ? "CPUUtilization" : "ComputeCapacity"
  native_dim_name  = local.is_provisioned ? "ClusterIdentifier" : "Workgroup"
  custom_cpu       = local.is_provisioned ? "cpu_utilization_pct" : "compute_capacity_rpus"
  cpu_title        = local.is_provisioned ? "2. CPU Utilization (%)" : "2. Serverless Compute Capacity (RPUs)"
}

resource "aws_cloudwatch_log_group" "details" {
  name              = local.log_group_name
  retention_in_days = var.retention_period_days
  kms_key_id        = var.log_group_kms_key_id != "" ? var.log_group_kms_key_id : null
}

resource "aws_cloudwatch_dashboard" "redwatch_360" {
  dashboard_name = "RedWatch-Redshift-360-${var.environment}"
  dashboard_body = jsonencode({
    widgets = [
      {
        type   = "text"
        x      = 0
        y      = 0
        width  = 24
        height = 3
        properties = {
          markdown = "# RedWatch-Redshift-360 — `${local.target_id}` (${var.redshift_deployment_type})\n**Environment:** `${var.environment}` | **Database:** `${var.database_name}` | **Region:** `${var.aws_region}` | **Namespace:** `${var.cloudwatch_namespace}` | **Log Group:** `${local.log_group_name}`"
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 3
        width  = 12
        height = 6
        properties = {
          title   = local.cpu_title
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Average"
          period  = 300
          metrics = [
            [local.native_namespace, local.native_metric, local.native_dim_name, local.target_id],
            [var.cloudwatch_namespace, local.custom_cpu, "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "cluster_health"]
          ]
        }
      },
      {
        type   = "metric"
        x      = 12
        y      = 3
        width  = 12
        height = 6
        properties = {
          title   = "3. Storage, Connections & Active Sessions"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Average"
          period  = 300
          metrics = [
            [var.cloudwatch_namespace, "storage_utilization_pct", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "cluster_health"],
            [var.cloudwatch_namespace, "database_connections", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "cluster_health"],
            [var.cloudwatch_namespace, "active_sessions", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "cluster_health"]
          ]
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 9
        width  = 12
        height = 6
        properties = {
          title   = "4. Schema Storage Analytics (GB)"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Average"
          period  = 3600
          metrics = [
            [
              {
                expression = "SEARCH('{${var.cloudwatch_namespace},ClusterId,Environment,Database,Collector,Schema} MetricName=\"schema_storage_gb\" ClusterId=\"${local.target_id}\"', 'Average', 3600)"
                id         = "e1"
              }
            ]
          ]
        }
      },
      {
        type   = "log"
        x      = 12
        y      = 9
        width  = 12
        height = 6
        properties = {
          title   = "5. Largest Tables (Top Storage GB)"
          region  = var.aws_region
          stacked = false
          view    = "table"
          query   = "SOURCE '${local.log_group_name}' | fields @timestamp, metadata.schema as schema, metadata.table as table_name, metric_value as size_gb, metadata.row_count as rows | filter metric_name = \"table_storage_gb\" | sort metric_value desc | limit 25"
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 15
        width  = 12
        height = 6
        properties = {
          title   = "6. Storage Growth & Total Capacity"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Average"
          period  = 3600
          metrics = [
            [var.cloudwatch_namespace, "total_storage_gb", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "storage"],
            [var.cloudwatch_namespace, "storage_growth_pct", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "storage"],
            [var.cloudwatch_namespace, "table_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "storage"]
          ]
        }
      },
      {
        type   = "metric"
        x      = 12
        y      = 15
        width  = 12
        height = 6
        properties = {
          title   = "7. Table Health (Vacuum / Analyze / Skew)"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Maximum"
          period  = 3600
          metrics = [
            [var.cloudwatch_namespace, "tables_needing_vacuum_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "table_health"],
            [var.cloudwatch_namespace, "tables_needing_analyze_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "table_health"],
            [var.cloudwatch_namespace, "max_table_unsorted_pct", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "table_health"],
            [var.cloudwatch_namespace, "max_table_skew_rows", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "table_health"]
          ]
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 21
        width  = 12
        height = 6
        properties = {
          title   = "8. Query Duration Percentiles (Avg / P50 / P95 / Max)"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Average"
          period  = 900
          metrics = [
            [var.cloudwatch_namespace, "query_duration_seconds_avg", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_performance"],
            [var.cloudwatch_namespace, "query_duration_seconds_p50", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_performance"],
            [var.cloudwatch_namespace, "query_duration_seconds_p95", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_performance"],
            [var.cloudwatch_namespace, "query_duration_seconds_max", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_performance"]
          ]
        }
      },
      {
        type   = "metric"
        x      = 12
        y      = 21
        width  = 12
        height = 6
        properties = {
          title   = "9. Query Queue Wait & Analyzed Count"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Average"
          period  = 900
          metrics = [
            [var.cloudwatch_namespace, "query_queue_seconds_avg", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_performance"],
            [var.cloudwatch_namespace, "query_queue_seconds_p95", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_performance"],
            [var.cloudwatch_namespace, "query_queue_seconds_max", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_performance"],
            [var.cloudwatch_namespace, "slow_queries_analyzed", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_performance"]
          ]
        }
      },
      {
        type   = "log"
        x      = 0
        y      = 27
        width  = 24
        height = 7
        properties = {
          title   = "10. Top 30 Slowest Queries (Logs Insights)"
          region  = var.aws_region
          stacked = false
          view    = "table"
          query   = "SOURCE '${local.log_group_name}' | fields @timestamp, metadata.query_id as query_id, metadata.user_id as user_id, metadata.query_type as query_type, metadata.status as status, metric_value as execution_seconds, metadata.queue_seconds as queue_seconds, metadata.returned_rows as returned_rows, metadata.query_text as query_text | filter metric_name = \"query_duration_seconds\" | sort metric_value desc | limit 30"
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 34
        width  = 12
        height = 6
        properties = {
          title   = "11. Query Resource Consumption (Scan MB)"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Average"
          period  = 900
          metrics = [
            [var.cloudwatch_namespace, "total_scan_mb", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_resource"],
            [var.cloudwatch_namespace, "query_scan_mb_p95", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_resource"],
            [var.cloudwatch_namespace, "query_scan_mb_max", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_resource"]
          ]
        }
      },
      {
        type   = "metric"
        x      = 12
        y      = 34
        width  = 12
        height = 6
        properties = {
          title   = "12. Disk Spill Analysis (MB & Spilling Query Count)"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Average"
          period  = 900
          metrics = [
            [var.cloudwatch_namespace, "total_disk_spill_mb", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_resource"],
            [var.cloudwatch_namespace, "query_disk_spill_mb_p95", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_resource"],
            [var.cloudwatch_namespace, "disk_spill_queries_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_resource"]
          ]
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 40
        width  = 12
        height = 6
        properties = {
          title   = "13. Workload and Concurrency"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Average"
          period  = 300
          metrics = [
            [var.cloudwatch_namespace, "active_queries_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "workload"],
            [var.cloudwatch_namespace, "queued_queries_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "workload"],
            [var.cloudwatch_namespace, "completed_queries_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "workload"],
            [var.cloudwatch_namespace, "total_queries_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "workload"],
            [var.cloudwatch_namespace, "query_throughput_per_min", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "workload"],
            [var.cloudwatch_namespace, "avg_queue_seconds", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "workload"]
          ]
        }
      },
      {
        type   = "metric"
        x      = 12
        y      = 40
        width  = 12
        height = 6
        properties = {
          title   = "14. Failed & Cancelled Queries"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Average"
          period  = 300
          metrics = [
            [var.cloudwatch_namespace, "failed_queries_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "workload"],
            [var.cloudwatch_namespace, "cancelled_queries_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "workload"],
            [var.cloudwatch_namespace, "query_failure_rate_pct", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "workload"]
          ]
        }
      },
      {
        type   = "log"
        x      = 0
        y      = 46
        width  = 12
        height = 6
        properties = {
          title   = "15. Table Maintenance Candidates (Logs Insights)"
          region  = var.aws_region
          stacked = false
          view    = "table"
          query   = "SOURCE '${local.log_group_name}' | fields @timestamp, metadata.schema as schema, metadata.table as table_name, metric_name, metric_value, metadata.diststyle as diststyle, metadata.sortkey1 as sortkey1 | filter metric_name in [\"table_unsorted_pct\", \"table_stats_off_pct\"] | sort metric_value desc | limit 25"
        }
      },
      {
        type   = "log"
        x      = 12
        y      = 46
        width  = 12
        height = 6
        properties = {
          title   = "16. Recent Threshold Violations (Logs Insights)"
          region  = var.aws_region
          stacked = false
          view    = "table"
          query   = "SOURCE '${local.log_group_name}' | fields @timestamp, severity, collector, metric_name, actual_value, threshold_value, message | filter event_type = \"threshold_violation\" | sort @timestamp desc | limit 25"
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 52
        width  = 12
        height = 6
        properties = {
          title   = "17. VP & Data Engineering Reliability KPIs (%)"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Average"
          period  = 900
          metrics = [
            [var.cloudwatch_namespace, "query_sla_compliance_pct", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "kpi"],
            [var.cloudwatch_namespace, "query_success_rate_pct", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "kpi"],
            [var.cloudwatch_namespace, "etl_failure_rate_pct", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "kpi"],
            [var.cloudwatch_namespace, "queue_wait_ratio_pct", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "kpi"],
            [var.cloudwatch_namespace, "spill_query_ratio_pct", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "kpi"]
          ]
        }
      },
      {
        type   = "metric"
        x      = 12
        y      = 52
        width  = 12
        height = 6
        properties = {
          title   = "18. Pipeline, FinOps & Usage KPIs"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Average"
          period  = 900
          metrics = [
            [var.cloudwatch_namespace, "etl_pipeline_queries_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "kpi"],
            [var.cloudwatch_namespace, "bi_select_queries_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "kpi"],
            [var.cloudwatch_namespace, "zero_row_heavy_scan_queries_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "kpi"],
            [var.cloudwatch_namespace, "wasted_scan_gb", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "kpi"],
            [var.cloudwatch_namespace, "estimated_query_scan_cost_usd", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "kpi"],
            [var.cloudwatch_namespace, "active_distinct_users_count", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "kpi"]
          ]
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 58
        width  = 24
        height = 6
        properties = {
          title   = "19. Monitoring Collector Health (1 = Healthy, 0 = Failed)"
          view    = "timeSeries"
          stacked = false
          region  = var.aws_region
          stat    = "Minimum"
          period  = 300
          metrics = [
            [var.cloudwatch_namespace, "collector_health", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "storage"],
            [var.cloudwatch_namespace, "collector_health", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_performance"],
            [var.cloudwatch_namespace, "collector_health", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "query_resource"],
            [var.cloudwatch_namespace, "collector_health", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "cluster_health"],
            [var.cloudwatch_namespace, "collector_health", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "workload"],
            [var.cloudwatch_namespace, "collector_health", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "table_health"],
            [var.cloudwatch_namespace, "collector_health", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "kpi"]
          ]
        }
      }
    ]
  })
}
