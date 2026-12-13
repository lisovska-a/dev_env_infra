variable "origin_dns_name" {
  description = "DNS name of the existing public ALB."
  type        = string
}

variable "origin_header" {
  description = "Shared secret checked by the ALB listener; generated in the root."
  type        = string
  sensitive   = true
}

variable "name" {
  type = string
}
