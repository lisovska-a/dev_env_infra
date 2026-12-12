data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "storage" {
  for_each      = toset(["artifacts", "access-logs"])
  bucket        = each.key == "artifacts" ? var.artifacts_bucket_name : var.access_logs_bucket_name
  force_destroy = true # Disposable dev storage, including object versions.
  tags          = { Name = "${each.key}-dev" }
}

resource "aws_s3_bucket_public_access_block" "storage" {
  for_each                = aws_s3_bucket.storage
  bucket                  = each.value.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "storage" {
  for_each = aws_s3_bucket.storage
  bucket   = each.value.id
  rule { object_ownership = "BucketOwnerEnforced" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "storage" {
  for_each = aws_s3_bucket.storage
  bucket   = each.value.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

resource "aws_s3_bucket_versioning" "artifacts" {
  bucket = aws_s3_bucket.storage["artifacts"].id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_policy" "storage" {
  for_each = aws_s3_bucket.storage
  bucket   = each.value.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat([{
      Sid       = "RequireTLS"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [each.value.arn, "${each.value.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
      }], each.key == "access-logs" ? [{
      Sid       = "ArtifactAccessLogs"
      Effect    = "Allow"
      Principal = { Service = "logging.s3.amazonaws.com" }
      Action    = "s3:PutObject"
      Resource  = "${each.value.arn}/s3/artifacts/*"
      Condition = {
        StringEquals = { "aws:SourceAccount" = data.aws_caller_identity.current.account_id }
        ArnEquals    = { "aws:SourceArn" = aws_s3_bucket.storage["artifacts"].arn }
      }
    }] : [])
  })
}

resource "aws_s3_bucket_logging" "artifacts" {
  bucket        = aws_s3_bucket.storage["artifacts"].id
  target_bucket = aws_s3_bucket.storage["access-logs"].id
  target_prefix = "s3/artifacts/"
  depends_on    = [aws_s3_bucket_policy.storage]
}
