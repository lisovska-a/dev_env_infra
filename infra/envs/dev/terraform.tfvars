# Dev settings. Terraform loads this file automatically.
aws_region = "us-east-1"

repository_name = "app-image-dev"

app_image = "432649419320.dkr.ecr.us-east-1.amazonaws.com/app-image-dev@sha256:6b257d6c328053e59348e7df77752506ae170e52e72df9b6eec8a9a5cd89a186"

# Optionally pin the selected Ubuntu AMI here after reviewing the first plan.
ami_id = null

# Empty selects the first two available standard AZs.
# To select explicitly: ["us-east-1a", "us-east-1b"]
availability_zones = []

# Set false to remove ECR/SSM interface endpoints; S3 and NAT stay enabled.
enable_interface_endpoints = true
