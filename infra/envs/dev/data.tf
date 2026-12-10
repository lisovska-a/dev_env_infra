data "aws_availability_zones" "available" {
  state = "available"

  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}

# Created by the independent ECR seed workflow before this environment.
data "aws_ecr_repository" "application" {
  name = var.repository_name
}
