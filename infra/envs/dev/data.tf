data "aws_availability_zones" "available" {
  state = "available"

  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}

# Created by the independent ECR seed workflow before this environment.
data "aws_ecr_repository" "application" {
  count = var.lookup_ecr_repository ? 1 : 0
  name  = var.repository_name
}
