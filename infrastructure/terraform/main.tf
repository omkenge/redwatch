data "aws_caller_identity" "current" {}

locals {
  target_id          = var.redshift_deployment_type == "provisioned" ? var.cluster_identifier : var.workgroup_name
  create_s3_bucket   = var.enable_s3_export && var.s3_bucket_name == ""
  effective_s3       = local.create_s3_bucket ? aws_s3_bucket.history[0].id : var.s3_bucket_name
  create_lambda_role = var.existing_runtime_role_arn == ""
  runtime_role_arn   = local.create_lambda_role ? aws_iam_role.lambda_runtime[0].arn : var.existing_runtime_role_arn
}
