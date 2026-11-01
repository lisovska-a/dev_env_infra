# Dev settings. Terraform loads this file automatically.
aws_region = "us-east-1"

repository_name = "app-image-dev"

# Empty selects the first two available standard AZs.
# To select explicitly: ["us-east-1a", "us-east-1b"]
availability_zones = []

# Set false to remove ECR/SSM interface endpoints; S3 and NAT stay enabled.
enable_interface_endpoints = false
