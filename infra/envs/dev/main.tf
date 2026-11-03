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
  ami_id                = var.ami_id
  user_data = templatefile("${path.module}/../../templates/app-user-data.sh.tftpl", {
    aws_region = var.aws_region
    app_image  = var.app_image
  })

  # Bootstrap needs working NAT routes, and targets need an ALB listener/SG rules.
  depends_on = [module.network, module.alb]
}
