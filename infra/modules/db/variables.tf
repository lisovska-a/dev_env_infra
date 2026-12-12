variable "vpc_id" {
  type = string
}

variable "private_subnet_ids" {
  description = "Isolated DB subnet IDs in at least two availability zones."
  type        = list(string)

  validation {
    condition     = length(distinct(var.private_subnet_ids)) >= 2
    error_message = "Provide at least two distinct DB subnets."
  }
}

variable "app_security_group_id" {
  description = "Only instances with this security group may reach PostgreSQL."
  type        = string
}

variable "engine_version" {
  description = "PostgreSQL version; a major version lets RDS choose its default minor."
  type        = string
  default     = "17"
}

variable "instance_class" {
  type    = string
  default = "db.t3.micro"
}

variable "multi_az" {
  description = "Create an AWS-managed synchronous standby in another AZ."
  type        = bool
  default     = true
}

variable "allocated_storage" {
  description = "Initial gp3 storage in GiB."
  type        = number
  default     = 20

  validation {
    condition     = var.allocated_storage >= 20 && floor(var.allocated_storage) == var.allocated_storage
    error_message = "PostgreSQL gp3 storage must be an integer of at least 20 GiB."
  }
}

variable "backup_retention_days" {
  type    = number
  default = 7

  validation {
    condition     = var.backup_retention_days >= 1 && var.backup_retention_days <= 35 && floor(var.backup_retention_days) == var.backup_retention_days
    error_message = "Backup retention must be an integer from 1 to 35 days."
  }
}

variable "skip_final_snapshot" {
  description = "Dev teardown defaults to removing data without a retained final snapshot."
  type        = bool
  default     = true

  validation {
    condition     = var.skip_final_snapshot || can(regex("^[a-z][a-z0-9-]*-dev$", var.final_snapshot_identifier))
    error_message = "When retaining a final snapshot, set a unique lowercase identifier ending in -dev."
  }
}

variable "final_snapshot_identifier" {
  description = "Unique final snapshot name, required if skip_final_snapshot is false."
  type        = string
  default     = null
}

variable "identifier" {
  type = string
}

variable "db_name" {
  type = string
}

variable "username" {
  type = string
}
