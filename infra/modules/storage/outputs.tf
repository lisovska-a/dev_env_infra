output "artifacts_bucket_arn" { value = aws_s3_bucket.storage["artifacts"].arn }
output "artifacts_bucket_name" { value = aws_s3_bucket.storage["artifacts"].id }
output "access_logs_bucket_name" { value = aws_s3_bucket.storage["access-logs"].id }
