variable "vpc_id" {
  type = string
}

variable "public_subnet_ids" {
  description = "Public web subnets in two availability zones."
  type        = list(string)
}

variable "app_security_group_id" {
  description = "Existing app SG; receive HTTP only from the ALB SG."
  type        = string
}

variable "name" {
  type = string
}

variable "target_group_name" {
  type = string
}

variable "origin_header" {
  description = "Only our CloudFront distribution can forward application requests."
  type        = string
  sensitive   = true
}
