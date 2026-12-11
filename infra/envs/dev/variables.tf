variable "db_engine_version" {
  description = "PostgreSQL engine version."
  type        = string
  default     = "17"
}

variable "db_instance_class" {
  type    = string
  default = "db.t3.micro"
}

variable "db_multi_az" {
  description = "Enable the synchronous standby database in a second AZ."
  type        = bool
  default     = true
}

variable "db_allocated_storage" {
  description = "PostgreSQL gp3 storage in GiB."
  type        = number
  default     = 20
}

variable "db_backup_retention_days" {
  type    = number
  default = 7
}

variable "db_skip_final_snapshot" {
  description = "Skip the final snapshot on dev teardown; automated backups still run while the DB exists."
  type        = bool
  default     = true
}

variable "db_final_snapshot_identifier" {
  description = "Unique name ending in -dev, required when retaining a final snapshot."
  type        = string
  default     = null
}

variable "ami_id" {
  description = "Optional pinned Ubuntu 24.04 LTS x86-64 AMI; null selects the latest official image."
  type        = string
  default     = null
}

variable "repository_name" {
  description = "Private ECR repository name; use a name ending in -dev to match IAM permissions."
  type        = string
}

variable "aws_region" {
  description = "AWS region for the dev infrastructure. Keep consistent with bootstrap."
  type        = string
  default     = "us-east-1"
}

variable "availability_zones" {
  description = "Optional pair of AZ names; otherwise use the first two available standard AZs."
  type        = list(string)
  default     = []

  validation {
    condition     = length(var.availability_zones) == 0 || (length(var.availability_zones) == 2 && length(distinct(var.availability_zones)) == 2)
    error_message = "Provide either no AZs or two distinct AZ names."
  }
}

variable "enable_interface_endpoints" {
  description = "Create ECR and SSM interface endpoints in both app subnets. Set false to remove them."
  type        = bool
  default     = true
}

variable "enable_github_runner" {
  description = "Enable after creating the GitHub token SecureString outside Terraform."
  type        = bool
  default     = false
}

variable "github_repository" {
  description = "GitHub owner/repository for the self-hosted runner."
  type        = string
  default     = "lisovska-a/dev_env_infra"
  validation {
    condition     = can(regex("^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", var.github_repository))
    error_message = "Use owner/repository, without a URL."
  }
}

variable "github_token_parameter_name" {
  description = "Existing SecureString containing a fine-grained GitHub PAT; use the default aws/ssm encryption key."
  type        = string
  default     = "/dev/github/runner-token"
  validation {
    condition     = can(regex("^/[A-Za-z0-9_./-]+$", var.github_token_parameter_name))
    error_message = "Use an absolute SSM parameter path."
  }
}

variable "lookup_ecr_repository" {
  description = "Validate the seed repository normally; false is for teardown when ECR is already absent."
  type        = bool
  default     = true
}
