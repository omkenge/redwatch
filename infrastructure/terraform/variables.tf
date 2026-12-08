variable "aws_region" {
  type        = string
  description = "AWS region for RedWatch resources."
  default     = "us-east-1"
}

variable "environment" {
  type        = string
  description = "Deployment environment (dev, staging, production)."
  default     = "production"
}

variable "redshift_deployment_type" {
  type        = string
  description = "Redshift deployment type: provisioned or serverless."
  default     = "provisioned"
  validation {
    condition     = contains(["provisioned", "serverless"], var.redshift_deployment_type)
    error_message = "redshift_deployment_type must be 'provisioned' or 'serverless'."
  }
}

variable "cluster_identifier" {
  type        = string
  description = "Redshift Provisioned cluster identifier."
  default     = ""
}

variable "workgroup_name" {
  type        = string
  description = "Redshift Serverless workgroup name."
  default     = ""
}

variable "database_name" {
  type        = string
  description = "Target Redshift database name."
  default     = "dev"
}

variable "authentication_mode" {
  type        = string
  description = "Redshift Data API auth mode: iam or secrets_manager."
  default     = "iam"
}

variable "db_user" {
  type        = string
  description = "Redshift database user for provisioned IAM authentication."
  default     = "redwatch_monitor"
}

variable "secret_arn" {
  type        = string
  description = "Optional Secrets Manager ARN for Redshift credentials."
  default     = ""
}

variable "monitoring_interval_minutes" {
  type        = number
  description = "Collection cadence in minutes."
  default     = 15
}

variable "enabled_collectors" {
  type        = string
  description = "Comma-separated list of enabled collectors."
  default     = "storage,query_performance,query_resource,cluster_health,workload,table_health,kpi"
}

variable "cloudwatch_namespace" {
  type        = string
  description = "CloudWatch custom metric namespace."
  default     = "RedWatch/Redshift"
}

variable "enable_s3_export" {
  type        = bool
  description = "Whether to enable S3 Parquet historical export."
  default     = false
}

variable "s3_bucket_name" {
  type        = string
  description = "Optional existing S3 bucket name for Parquet export."
  default     = ""
}

variable "retention_period_days" {
  type        = number
  description = "Retention period in days for logs and historical S3 data."
  default     = 90
}

variable "lambda_package_path" {
  type        = string
  description = "Local path to the built RedWatch Lambda collector.zip package."
  default     = "../../dist/lambda/collector.zip"
}

variable "existing_runtime_role_arn" {
  type        = string
  description = "Optional existing IAM role ARN for Lambda execution."
  default     = ""
}

variable "cpu_threshold" {
  type    = number
  default = 80
}

variable "storage_threshold" {
  type    = number
  default = 85
}

variable "query_duration_threshold_seconds" {
  type    = number
  default = 300
}

variable "alert_email" {
  type        = string
  description = "Optional email address for SNS alarm notifications."
  default     = ""
}

variable "log_group_kms_key_id" {
  type        = string
  description = "Optional KMS CMK ARN for encrypting CloudWatch Log Groups."
  default     = ""
}
