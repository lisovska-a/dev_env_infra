# Dev settings. Terraform loads this file automatically.
aws_region = "us-east-1"

repository_name = "app-image-dev"

db_engine_version        = "17"
db_instance_class        = "db.t3.micro"
db_multi_az              = true
db_allocated_storage     = 20
db_backup_retention_days = 7

# Keep dev teardown clean. Set false and provide a unique final snapshot name to retain data.
db_skip_final_snapshot       = true
db_final_snapshot_identifier = null


# Optionally pin the selected Ubuntu AMI here after reviewing the first plan.
ami_id = null

# Empty selects the first two available standard AZs.
# To select explicitly: ["us-east-1a", "us-east-1b"]
availability_zones = []

# Set false to remove ECR/SSM interface endpoints; S3 and NAT stay enabled.
enable_interface_endpoints = true

# Create this SecureString manually before enabling the runner. Never put its value here.
enable_github_runner        = true
github_repository           = "lisovska-a/dev_env_infra"
github_token_parameter_name = "/dev/github/runner-token"
