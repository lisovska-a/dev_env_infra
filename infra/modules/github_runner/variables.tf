variable "vpc_id" { type = string }
variable "private_subnet_ids" { type = list(string) }
variable "repository_arn" { type = string }
variable "artifacts_bucket_arn" { type = string }
variable "github_repository" { type = string }
variable "token_parameter_name" { type = string }
variable "aws_region" { type = string }
variable "enable_interface_endpoints" { type = bool }
variable "endpoint_security_group_id" { type = string }
variable "ami_id" {
  type    = string
  default = null
}

variable "name" {
  type = string
}
