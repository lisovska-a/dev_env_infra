variable "private_subnet_ids" {
  description = "Private app subnets; ASG maintains one instance total across this pair."
  type        = list(string)
}

variable "app_security_group_id" {
  type = string
}

variable "target_group_arn" {
  type = string
}

variable "repository_arn" {
  description = "Only this ECR repository can be pulled by the instance role."
  type        = string
}

variable "user_data" {
  description = "Rendered Ubuntu bootstrap script. Must contain no credentials."
  type        = string
}

variable "ami_id" {
  description = "Optional pinned Ubuntu 24.04 LTS x86-64 AMI. Null selects the latest official image."
  type        = string
  default     = null
}

variable "database_secret_arn" {
  description = "Exact RDS-managed secret readable by backend migration commands."
  type        = string
}

variable "name" {
  type = string
}

variable "instance_role_name" {
  type = string
}

variable "project_name" {
  type = string
}
