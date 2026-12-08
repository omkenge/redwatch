resource "aws_sns_topic" "alerts" {
  name              = "redwatch-${var.environment}-alerts"
  kms_master_key_id = "alias/aws/sns"
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.alert_email != "" ? 1 : 0
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_cloudwatch_metric_alarm" "high_cpu" {
  count               = var.redshift_deployment_type == "provisioned" ? 1 : 0
  alarm_name          = "redwatch-${var.environment}-high-cpu"
  alarm_description   = "Redshift CPU utilization exceeded configured threshold."
  namespace           = var.cloudwatch_namespace
  metric_name         = "cpu_utilization_pct"
  statistic           = "Average"
  period              = 300
  evaluation_periods  = 2
  threshold           = var.cpu_threshold
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  dimensions = {
    ClusterId   = var.cluster_identifier
    Environment = var.environment
    Database    = var.database_name
    Collector   = "cluster_health"
  }
  alarm_actions = [aws_sns_topic.alerts.arn]
}

resource "aws_cloudwatch_metric_alarm" "collector_health" {
  alarm_name          = "redwatch-${var.environment}-collector-health"
  alarm_description   = "RedWatch collector failure or missing telemetry detected."
  namespace           = var.cloudwatch_namespace
  metric_name         = "collector_health"
  statistic           = "Minimum"
  period              = 900
  evaluation_periods  = 2
  threshold           = 1
  comparison_operator = "LessThanThreshold"
  treat_missing_data  = "breaching"
  dimensions = {
    ClusterId   = local.target_id
    Environment = var.environment
    Database    = var.database_name
    Collector   = "workload"
  }
  alarm_actions = [aws_sns_topic.alerts.arn]
}
