locals {
  interface_services = var.enable_interface_endpoints ? toset(["ecr.api", "ecr.dkr", "ssm", "ssmmessages"]) : toset([])
}

# Associates an AWS-managed S3 prefix-list route with the app route table.
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.vpc_dev.id
  service_name      = data.aws_vpc_endpoint_service.s3.service_name
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.tiers["app"].id]
  tags              = { Name = "s3-endpoint-dev" }
}

data "aws_vpc_endpoint_service" "s3" {
  service      = "s3"
  service_type = "Gateway"
}

data "aws_vpc_endpoint_service" "interface" {
  for_each = local.interface_services

  service      = each.key
  service_type = "Interface"
}

resource "aws_security_group" "endpoints" {
  count = var.enable_interface_endpoints ? 1 : 0

  name        = "endpoints-dev"
  description = "HTTPS to private ECR and SSM endpoint interfaces"
  vpc_id      = aws_vpc.vpc_dev.id
  tags        = { Name = "endpoints-dev" }
}

resource "aws_vpc_security_group_ingress_rule" "endpoints_https" {
  count = var.enable_interface_endpoints ? 1 : 0

  security_group_id            = aws_security_group.endpoints[0].id
  referenced_security_group_id = aws_security_group.application.id
  description                  = "HTTPS from application instances"
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
}

resource "aws_vpc_endpoint" "interface" {
  for_each = local.interface_services

  vpc_id              = aws_vpc.vpc_dev.id
  service_name        = data.aws_vpc_endpoint_service.interface[each.key].service_name
  vpc_endpoint_type   = "Interface"
  private_dns_enabled = true
  subnet_ids          = [aws_subnet.tiers["app-a"].id, aws_subnet.tiers["app-b"].id]
  security_group_ids  = [aws_security_group.endpoints[0].id]
  tags                = { Name = "${replace(each.key, ".", "-")}-endpoint-dev" }
}
