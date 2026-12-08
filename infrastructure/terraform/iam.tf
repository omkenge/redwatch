resource "aws_iam_role" "lambda_runtime" {
  count = local.create_lambda_role ? 1 : 0
  name  = "redwatch-${var.environment}-collector-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = {
          "aws:SourceAccount" = data.aws_caller_identity.current.account_id
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "lambda_runtime" {
  count = local.create_lambda_role ? 1 : 0
  name  = "redwatch-runtime-policy"
  role  = aws_iam_role.lambda_runtime[0].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(
      [
        {
          Sid    = "LambdaAndDetailLogs"
          Effect = "Allow"
          Action = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"]
          Resource = [
            "arn:aws:logs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/lambda/redwatch-${var.environment}-collector:*",
            "arn:aws:logs:${var.aws_region}:${data.aws_caller_identity.current.account_id}:log-group:/redwatch/${var.environment}/*:*"
          ]
        },
        {
          Sid    = "RedshiftDataApiExecute"
          Effect = "Allow"
          Action = "redshift-data:ExecuteStatement"
          Resource = [
            "arn:aws:redshift:${var.aws_region}:${data.aws_caller_identity.current.account_id}:cluster:*",
            "arn:aws:redshift-serverless:${var.aws_region}:${data.aws_caller_identity.current.account_id}:workgroup/*"
          ]
        },
        {
          Sid    = "RedshiftDataApiReadResults"
          Effect = "Allow"
          Action = [
            "redshift-data:DescribeStatement",
            "redshift-data:GetStatementResult",
            "redshift-data:ListStatements"
          ]
          Resource = "*"
        },
        {
          Sid    = "RedshiftIAMCredentials"
          Effect = "Allow"
          Action = ["redshift:GetClusterCredentials", "redshift-serverless:GetCredentials"]
          Resource = [
            "arn:aws:redshift:${var.aws_region}:${data.aws_caller_identity.current.account_id}:cluster:*",
            "arn:aws:redshift:${var.aws_region}:${data.aws_caller_identity.current.account_id}:dbname:*/*",
            "arn:aws:redshift:${var.aws_region}:${data.aws_caller_identity.current.account_id}:dbuser:*/*",
            "arn:aws:redshift-serverless:${var.aws_region}:${data.aws_caller_identity.current.account_id}:workgroup/*"
          ]
        },
        {
          Sid    = "ReadCloudWatchAndMetadata"
          Effect = "Allow"
          Action = [
            "cloudwatch:GetMetricStatistics",
            "cloudwatch:ListMetrics",
            "redshift:DescribeClusters",
            "redshift-serverless:GetWorkgroup",
            "sts:GetCallerIdentity"
          ]
          Resource = "*"
        },
        {
          Sid      = "PublishRedWatchMetrics"
          Effect   = "Allow"
          Action   = "cloudwatch:PutMetricData"
          Resource = "*"
          Condition = {
            StringEquals = { "cloudwatch:namespace" = var.cloudwatch_namespace }
          }
        }
      ],
      local.effective_s3 != "" ? [{
        Sid      = "S3ParquetExport"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:ListBucket"]
        Resource = ["arn:aws:s3:::${local.effective_s3}", "arn:aws:s3:::${local.effective_s3}/*"]
      }] : [],
      var.secret_arn != "" ? [{
        Sid      = "SecretsManagerRead"
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = var.secret_arn
      }] : []
    )
  })
}

resource "aws_iam_role" "scheduler" {
  name = "redwatch-${var.environment}-scheduler-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "scheduler.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = {
          "aws:SourceAccount" = data.aws_caller_identity.current.account_id
        }
      }
    }]
  })
}

resource "aws_iam_role_policy" "scheduler_invoke" {
  name = "redwatch-scheduler-invoke"
  role = aws_iam_role.scheduler.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "lambda:InvokeFunction"
      Resource = aws_lambda_function.collector.arn
    }]
  })
}
