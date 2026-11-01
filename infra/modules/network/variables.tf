variable "availability_zones" {
  description = "The two availability zones used for subnet slots A and B."
  type        = list(string)

  validation {
    condition     = length(var.availability_zones) == 2 && length(distinct(var.availability_zones)) == 2
    error_message = "Exactly two distinct availability zones are required."
  }
}

variable "enable_interface_endpoints" {
  description = "Whether to create ECR/SSM interface endpoints and their security group."
  type        = bool
  default     = true
}
