variable "repository_name" {
  description = "Private repository name; must match the deployment role's *-dev scope."
  type        = string
}

variable "force_delete" {
  description = "Allow deletion of a non-empty repository during dev teardown."
  type        = bool
  default     = false
}
