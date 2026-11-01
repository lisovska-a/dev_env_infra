output "vpc_id" {
  value = aws_vpc.vpc_dev.id
}

output "subnets" {
  value = {
    for name, subnet in aws_subnet.tiers : name => {
      id                = subnet.id
      cidr              = subnet.cidr_block
      availability_zone = subnet.availability_zone
      visibility        = local.subnets[name].tier == "web" ? "public" : "private"
    }
  }
}

output "route_table_ids" {
  value = { for tier, table in aws_route_table.tiers : tier => table.id }
}

output "nat_gateway_id" {
  value = aws_nat_gateway.outbound.id
}

output "app_security_group_id" {
  value = aws_security_group.application.id
}

output "endpoint_security_group_id" {
  value = var.enable_interface_endpoints ? aws_security_group.endpoints[0].id : null
}

output "endpoint_ids" {
  value = merge(
    { s3 = aws_vpc_endpoint.s3.id },
    { for service, endpoint in aws_vpc_endpoint.interface : service => endpoint.id }
  )
}
