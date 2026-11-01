output "network" {
  description = "Network IDs and subnet layout for inspection and later workload modules."
  value = {
    vpc_id                     = module.network.vpc_id
    subnets                    = module.network.subnets
    route_table_ids            = module.network.route_table_ids
    nat_gateway_id             = module.network.nat_gateway_id
    app_security_group_id      = module.network.app_security_group_id
    endpoint_security_group_id = module.network.endpoint_security_group_id
    endpoint_ids               = module.network.endpoint_ids
  }
}

output "ecr_repository_url" {
  description = "Private image repository used by the local publish script."
  value       = module.ecr.repository_url
}

output "ecr_repository_arn" {
  description = "Scope the future instance role's ECR pull permissions to this ARN."
  value       = module.ecr.repository_arn
}
