resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/redwatch-${var.environment}-collector"
  retention_in_days = 30
  kms_key_id        = var.log_group_kms_key_id != "" ? var.log_group_kms_key_id : null
}

resource "aws_lambda_function" "collector" {
  function_name    = "redwatch-${var.environment}-collector"
  description      = "RedWatch shared Redshift observability engine Lambda runner."
  role             = local.runtime_role_arn
  runtime          = "python3.12"
  handler          = "handler.lambda_handler"
  filename         = var.lambda_package_path
  source_code_hash = filebase64sha256(var.lambda_package_path)
  timeout          = 300
  memory_size      = 512

  environment {
    variables = {
      REDWATCH_ENVIRONMENT         = var.environment
      REDWATCH_AWS_REGION          = var.aws_region
      REDWATCH_REDSHIFT_TYPE       = var.redshift_deployment_type
      REDWATCH_REDSHIFT_CLUSTER_ID = var.cluster_identifier
      REDWATCH_REDSHIFT_WORKGROUP  = var.workgroup_name
      REDWATCH_REDSHIFT_DATABASE   = var.database_name
      REDWATCH_REDSHIFT_AUTH       = var.authentication_mode
      REDWATCH_REDSHIFT_DB_USER    = var.db_user
      REDWATCH_REDSHIFT_SECRET_ARN = var.secret_arn
      REDWATCH_ENABLED_COLLECTORS  = var.enabled_collectors
      REDWATCH_CW_ENABLED          = "true"
      REDWATCH_CW_NAMESPACE        = var.cloudwatch_namespace
      REDWATCH_CW_LOG_GROUP        = aws_cloudwatch_log_group.details.name
      REDWATCH_S3_ENABLED          = tostring(var.enable_s3_export)
      REDWATCH_S3_BUCKET           = local.effective_s3
      REDWATCH_SQL_DIR             = "/var/task/sql"
    }
  }

  depends_on = [aws_cloudwatch_log_group.lambda]
}
