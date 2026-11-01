locals {
  subnets = {
    web-a = { cidr = "10.0.0.0/24", az_index = 0, tier = "web" }
    web-b = { cidr = "10.0.1.0/24", az_index = 1, tier = "web" }
    app-a = { cidr = "10.0.2.0/24", az_index = 0, tier = "app" }
    app-b = { cidr = "10.0.3.0/24", az_index = 1, tier = "app" }
    db-a  = { cidr = "10.0.4.0/24", az_index = 0, tier = "db" }
    db-b  = { cidr = "10.0.5.0/24", az_index = 1, tier = "db" }
  }
}

resource "aws_vpc" "vpc_dev" {
  cidr_block           = "10.0.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = { Name = "vpc-dev" }
}

resource "aws_subnet" "tiers" {
  for_each = local.subnets

  vpc_id                  = aws_vpc.vpc_dev.id
  cidr_block              = each.value.cidr
  availability_zone       = var.availability_zones[each.value.az_index]
  map_public_ip_on_launch = false

  tags = {
    Name = "${each.key}-dev"
    Tier = each.value.tier
  }
}

resource "aws_internet_gateway" "internet" {
  vpc_id = aws_vpc.vpc_dev.id
  tags   = { Name = "internet-gateway-dev" }
}

resource "aws_eip" "nat_address" {
  domain = "vpc"
  tags   = { Name = "nat-ip-dev" }
}

resource "aws_nat_gateway" "outbound" {
  allocation_id = aws_eip.nat_address.id
  subnet_id     = aws_subnet.tiers["web-a"].id
  tags          = { Name = "nat-dev" }

  # Public NAT needs the IGW attached; allocation_id/subnet_id don't express this.
  depends_on = [aws_internet_gateway.internet]
}

resource "aws_route_table" "tiers" {
  for_each = toset(["web", "app", "db"])

  vpc_id = aws_vpc.vpc_dev.id
  tags   = { Name = "${each.key}-routes-dev" }
}

resource "aws_route_table_association" "subnet_routes" {
  for_each = local.subnets

  subnet_id      = aws_subnet.tiers[each.key].id
  route_table_id = aws_route_table.tiers[each.value.tier].id
}

resource "aws_route" "public_internet" {
  route_table_id         = aws_route_table.tiers["web"].id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.internet.id
}

resource "aws_route" "app_egress" {
  route_table_id         = aws_route_table.tiers["app"].id
  destination_cidr_block = "0.0.0.0/0"
  nat_gateway_id         = aws_nat_gateway.outbound.id
}

# DB subnets only have the VPC's local route; no internet or NAT default route.
# The later backend ASG will use this group. Application ingress comes with ALB.
resource "aws_security_group" "application" {
  name        = "app-dev"
  description = "Private application instances"
  vpc_id      = aws_vpc.vpc_dev.id
  tags        = { Name = "app-dev" }
}

resource "aws_vpc_security_group_egress_rule" "application_outbound" {
  security_group_id = aws_security_group.application.id
  description       = "Outbound bootstrap, AWS APIs, and database connections"
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}
