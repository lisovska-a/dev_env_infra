module "network" {
  source = "../../modules/network"

  availability_zones         = local.availability_zones
  enable_interface_endpoints = var.enable_interface_endpoints
}

module "ecr" {
  source = "../../modules/ecr"

  repository_name = var.repository_name
  force_delete = true
}
