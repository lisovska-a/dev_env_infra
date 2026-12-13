output "domain_name" {
  value = aws_cloudfront_distribution.application.domain_name
}

output "distribution_id" {
  value = aws_cloudfront_distribution.application.id
}
