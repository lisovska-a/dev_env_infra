terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region              = var.aws_region
  allowed_account_ids = ["432649419320"]

  default_tags {
    tags = {
      Environment = "dev"
      Project     = "dev_env_infra"
      ManagedBy   = "Terraform"
    }
  }
}
