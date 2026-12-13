module "network" {
  source = "../../modules/network"

  availability_zones         = local.availability_zones
  enable_interface_endpoints = var.enable_interface_endpoints
}

module "db" {
  source = "../../modules/db"

  identifier = var.db_identifier
  db_name    = var.db_name
  username   = var.db_username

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

  name              = var.alb_name
  target_group_name = var.app_target_group_name
  origin_header     = random_password.origin_header.result

  vpc_id                = module.network.vpc_id
  public_subnet_ids     = [module.network.subnets["web-a"].id, module.network.subnets["web-b"].id]
  app_security_group_id = module.network.app_security_group_id

  depends_on = [module.network]
}

module "ec2" {
  source = "../../modules/ec2"

  name               = var.app_asg_name
  instance_role_name = var.app_instance_role_name
  project_name       = var.project_name

  private_subnet_ids    = [module.network.subnets["app-a"].id, module.network.subnets["app-b"].id]
  app_security_group_id = module.network.app_security_group_id
  target_group_arn      = module.alb.target_group_arn
  repository_arn        = local.repository_arn
  database_secret_arn   = module.db.master_secret_arn
  ami_id                = var.ami_id
  user_data = templatefile("${path.module}/../../templates/app-user-data.sh.tftpl", {
    aws_region = var.aws_region
  })

  # Bootstrap needs working NAT routes. The ALB target output waits for its rules.
  # Publish the association BEFORE launching: ASG waits for app health, which
  # requires the association to install Docker and start the initial container.
  depends_on = [module.network, aws_ssm_association.bootstrap_application]
}

module "storage" {
  source = "../../modules/storage"

  artifacts_bucket_name   = var.artifacts_bucket_name
  access_logs_bucket_name = var.access_logs_bucket_name
}

module "github_runner" {
  count  = var.enable_github_runner ? 1 : 0
  source = "../../modules/github_runner"

  name = var.runner_asg_name

  vpc_id                     = module.network.vpc_id
  private_subnet_ids         = [module.network.subnets["app-a"].id, module.network.subnets["app-b"].id]
  repository_arn             = local.repository_arn
  artifacts_bucket_arn       = module.storage.artifacts_bucket_arn
  github_repository          = var.github_repository
  token_parameter_name       = var.github_token_parameter_name
  aws_region                 = var.aws_region
  ami_id                     = var.ami_id
  enable_interface_endpoints = var.enable_interface_endpoints
  endpoint_security_group_id = module.network.endpoint_security_group_id

  depends_on = [module.network, module.storage]
}
