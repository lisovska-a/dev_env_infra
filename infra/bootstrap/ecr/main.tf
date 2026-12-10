terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

provider "aws" {
  region              = "us-east-1"
  allowed_account_ids = ["432649419320"]
  default_tags {
    tags = {
      Environment = "dev"
      Project     = "dev_env_infra"
      ManagedBy   = "Terraform"
    }
  }
}

module "ecr" {
  source = "../../modules/ecr"

  repository_name = "app-image-dev"
  force_delete    = true
}

output "repository_url" {
  value = module.ecr.repository_url
}

output "repository_arn" {
  value = module.ecr.repository_arn
}
