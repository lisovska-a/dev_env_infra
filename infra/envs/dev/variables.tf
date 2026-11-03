variable "app_image" {
  description = "Published application image pinned by digest in the configured ECR repository."
  type        = string

  validation {
    condition = (
      startswith(var.app_image, "432649419320.dkr.ecr.${var.aws_region}.amazonaws.com/${var.repository_name}@sha256:") &&
      can(regex("@sha256:[a-f0-9]{64}$", var.app_image))
    )
    error_message = "Use a digest URI from this account, aws_region, and repository_name."
  }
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
