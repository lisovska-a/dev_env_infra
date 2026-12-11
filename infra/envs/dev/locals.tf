locals {
  availability_zones = length(var.availability_zones) == 2 ? var.availability_zones : slice(sort(data.aws_availability_zones.available.names), 0, 2)
  repository_arn     = var.lookup_ecr_repository ? data.aws_ecr_repository.application[0].arn : "arn:aws:ecr:${var.aws_region}:432649419320:repository/${var.repository_name}"
  repository_url     = var.lookup_ecr_repository ? data.aws_ecr_repository.application[0].repository_url : "432649419320.dkr.ecr.${var.aws_region}.amazonaws.com/${var.repository_name}"
}
