locals {
  availability_zones = length(var.availability_zones) == 2 ? var.availability_zones : slice(sort(data.aws_availability_zones.available.names), 0, 2)
  repository_arn     = var.lookup_ecr_repository ? data.aws_ecr_repository.application[0].arn : "arn:aws:ecr:${var.aws_region}:${var.aws_account_id}:repository/${var.repository_name}"
  repository_url     = var.lookup_ecr_repository ? data.aws_ecr_repository.application[0].repository_url : "${var.aws_account_id}.dkr.ecr.${var.aws_region}.amazonaws.com/${var.repository_name}"

  # Only connection metadata is rendered here; the app fetches the password at runtime.
  app_runtime_environment = templatefile("${path.module}/../../templates/app-runtime.env.tftpl", {
    aws_region          = var.aws_region
    database_host       = module.db.address
    database_port       = module.db.port
    database_name       = module.db.db_name
    database_secret_arn = module.db.master_secret_arn
  })
}
