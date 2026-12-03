module "network" {
  source = "../../modules/network"

  availability_zones         = local.availability_zones
  enable_interface_endpoints = var.enable_interface_endpoints
}

module "ecr" {
  source = "../../modules/ecr"

  repository_name = var.repository_name
  force_delete    = true
}

module "db" {
  source = "../../modules/db"

  vpc_id                    = module.network.vpc_id
  private_subnet_ids        = [module.network.subnets["db-a"].id, module.network.subnets["db-b"].id]
  app_security_group_id     = module.network.app_security_group_id
  engine_version            = var.db_engine_version
  instance_class            = var.db_instance_class
  multi_az                  = var.db_multi_az
  allocated_storage         = var.db_allocated_storage
  backup_retention_days     = var.db_backup_retention_days
  skip_final_snapshot       = var.db_skip_final_snapshot
  final_snapshot_identifier = var.db_final_snapshot_identifier
}

module "alb" {
  source = "../../modules/alb"

  vpc_id                = module.network.vpc_id
  public_subnet_ids     = [module.network.subnets["web-a"].id, module.network.subnets["web-b"].id]
  app_security_group_id = module.network.app_security_group_id

  depends_on = [module.network]
}

module "ec2" {
  source = "../../modules/ec2"

  private_subnet_ids    = [module.network.subnets["app-a"].id, module.network.subnets["app-b"].id]
  app_security_group_id = module.network.app_security_group_id
  target_group_arn      = module.alb.target_group_arn
  repository_arn        = module.ecr.repository_arn
  database_secret_arn   = module.db.master_secret_arn
  ami_id                = var.ami_id
  user_data = templatefile("${path.module}/../../templates/app-user-data.sh.tftpl", {
    aws_region     = var.aws_region
    repository_url = module.ecr.repository_url
  })

  # Bootstrap needs working NAT routes, and targets need an ALB listener/SG rules.
  depends_on = [module.network, module.alb]
}

module "storage" {
  source = "../../modules/storage"
}

module "github_runner" {
  count  = var.enable_github_runner ? 1 : 0
  source = "../../modules/github_runner"

  vpc_id                     = module.network.vpc_id
  private_subnet_ids         = [module.network.subnets["app-a"].id, module.network.subnets["app-b"].id]
  repository_arn             = module.ecr.repository_arn
  artifacts_bucket_arn       = module.storage.artifacts_bucket_arn
  github_repository          = var.github_repository
  token_parameter_name       = var.github_token_parameter_name
  aws_region                 = var.aws_region
  ami_id                     = var.ami_id
  enable_interface_endpoints = var.enable_interface_endpoints
  endpoint_security_group_id = module.network.endpoint_security_group_id

  depends_on = [module.network, module.storage]
}
