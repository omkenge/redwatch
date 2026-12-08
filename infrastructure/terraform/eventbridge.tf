resource "aws_scheduler_schedule" "monitoring" {
  name        = "redwatch-${var.environment}-schedule"
  description = "Triggers RedWatch Redshift monitoring Lambda on configured cadence."
  state       = "ENABLED"

  flexible_time_window {
    mode = "OFF"
  }

  schedule_expression = "rate(${var.monitoring_interval_minutes} minutes)"

  target {
    arn      = aws_lambda_function.collector.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({ source = "eventbridge-scheduler" })

    retry_policy {
      maximum_retry_attempts       = 2
      maximum_event_age_in_seconds = 300
    }
  }
}
