output "alb_dns_name" {
  value = module.alb.dns_name
}

output "app_url" {
  value = "http://${module.alb.dns_name}"
}

output "health_url" {
  value = "http://${module.alb.dns_name}/health"
}

output "asg_name" {
  value = module.ec2.name
}

output "backend_ami_id" {
  value = module.ec2.ami_id
}

output "app_instance_role_arn" {
  value = module.ec2.instance_role_arn
}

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
