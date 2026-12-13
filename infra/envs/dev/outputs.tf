output "database" {
  description = "Private PostgreSQL connection metadata and the managed secret ARN; no password."
  value = {
    endpoint          = module.db.endpoint
    address           = module.db.address
    port              = module.db.port
    db_name           = module.db.db_name
    master_secret_arn = module.db.master_secret_arn
    security_group_id = module.db.security_group_id
  }
}

output "alb_dns_name" {
  value = module.alb.dns_name
}

output "app_url" {
  value = "https://${module.cloudfront.domain_name}"
}

output "health_url" {
  value = "https://${module.cloudfront.domain_name}/health"
}

output "cloudfront_distribution_id" {
  value = module.cloudfront.distribution_id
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

output "ssm_documents" {
  description = "Terraform-published command documents and their approved default versions."
  value = {
    bootstrap = {
      name           = aws_ssm_document.bootstrap_application.name
      version        = aws_ssm_document.bootstrap_application.default_version
      association_id = aws_ssm_association.bootstrap_application.association_id
    }
    deploy = {
      name    = aws_ssm_document.deploy_application.name
      version = aws_ssm_document.deploy_application.default_version
    }
    migrate = {
      name    = aws_ssm_document.migrate_database.name
      version = aws_ssm_document.migrate_database.default_version
    }
  }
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
  value       = local.repository_url
}

output "ecr_repository_arn" {
  description = "Existing ECR repository used by the app and runner instance roles."
  value       = local.repository_arn
}

output "artifacts_bucket_name" {
  value = module.storage.artifacts_bucket_name
}
output "access_logs_bucket_name" {
  value = module.storage.access_logs_bucket_name
}
output "github_runner" {
  value = var.enable_github_runner ? {
    asg_name          = module.github_runner[0].asg_name
    instance_role_arn = module.github_runner[0].instance_role_arn
    ami_id            = module.github_runner[0].ami_id
  } : null
}
