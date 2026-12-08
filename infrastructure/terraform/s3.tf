resource "aws_s3_bucket" "history" {
  count  = local.create_s3_bucket ? 1 : 0
  bucket = "redwatch-history-${var.environment}-${data.aws_caller_identity.current.account_id}-${var.aws_region}"
}

resource "aws_s3_bucket_public_access_block" "history" {
  count                   = local.create_s3_bucket ? 1 : 0
  bucket                  = aws_s3_bucket.history[0].id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "history" {
  count  = local.create_s3_bucket ? 1 : 0
  bucket = aws_s3_bucket.history[0].id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "history" {
  count  = local.create_s3_bucket ? 1 : 0
  bucket = aws_s3_bucket.history[0].id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "history" {
  count  = local.create_s3_bucket ? 1 : 0
  bucket = aws_s3_bucket.history[0].id
  rule {
    id     = "expire-historical-parquet"
    status = "Enabled"
    expiration {
      days = var.retention_period_days
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}

resource "aws_s3_bucket_policy" "enforce_tls" {
  count  = local.create_s3_bucket ? 1 : 0
  bucket = aws_s3_bucket.history[0].id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "EnforceTLSOnly"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.history[0].arn, "${aws_s3_bucket.history[0].arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}
