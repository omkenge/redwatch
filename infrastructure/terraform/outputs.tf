output "lambda_function_arn" {
  value = aws_lambda_function.collector.arn
}

output "dashboard_name" {
  value = aws_cloudwatch_dashboard.redwatch_360.dashboard_name
}

output "detail_log_group_name" {
  value = aws_cloudwatch_log_group.details.name
}

output "alerts_topic_arn" {
  value = aws_sns_topic.alerts.arn
}

output "historical_s3_bucket" {
  value = local.effective_s3
}
