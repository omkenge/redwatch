resource "aws_cloudwatch_log_group" "details" {
  name              = "/redwatch/${var.environment}/redshift/details"
  retention_in_days = var.retention_period_days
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
          markdown = "# RedWatch-Redshift-360 — `${local.target_id}` (${var.redshift_deployment_type})\n**Environment:** `${var.environment}` | **Database:** `${var.database_name}`"
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 3
        width  = 12
        height = 6
        properties = {
          title  = "CPU / Compute Utilization"
          view   = "timeSeries"
          region = var.aws_region
          stat   = "Average"
          period = 300
          metrics = [
            [var.cloudwatch_namespace, "cpu_utilization_pct", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "cluster_health"],
            [var.cloudwatch_namespace, "compute_capacity_rpus", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "cluster_health"]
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
          title  = "Storage Utilization & Capacity"
          view   = "timeSeries"
          region = var.aws_region
          stat   = "Average"
          period = 300
          metrics = [
            [var.cloudwatch_namespace, "storage_utilization_pct", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "cluster_health"],
            [var.cloudwatch_namespace, "total_storage_gb", "ClusterId", local.target_id, "Environment", var.environment, "Database", var.database_name, "Collector", "storage"]
          ]
        }
      }
    ]
  })
}
