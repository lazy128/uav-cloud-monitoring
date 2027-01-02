terraform {
  required_providers {
    aws = { source = "hashicorp/aws" }
  }
}
variable "name" { type = string }
variable "nat" { type = bool }
variable "region" { type = string }

data "aws_availability_zones" "available" { state = "available" }
locals {
  zones = slice(data.aws_availability_zones.available.names, 0, 2)
  subnets = merge([for i, tier in ["public", "app", "data"] : {
    for j, az in local.zones : "${tier}-${j}" => { az = az, tier = tier, cidr = cidrsubnet("10.42.0.0/16", 8, 10 * i + j) }
  }]...)
}
resource "aws_vpc" "main" {
  cidr_block           = "10.42.0.0/16"
  enable_dns_hostnames = true
  enable_dns_support   = true
  tags                 = { Name = var.name }
}
resource "aws_subnet" "tier" {
  for_each                = local.subnets
  vpc_id                  = aws_vpc.main.id
  availability_zone       = each.value.az
  cidr_block              = each.value.cidr
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.name}-${each.key}", Tier = each.value.tier }
}
resource "aws_internet_gateway" "igw" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = var.name }
}
resource "aws_route_table" "tier" {
  for_each = toset(["public", "app", "data"])
  vpc_id   = aws_vpc.main.id
  tags     = { Name = "${var.name}-${each.key}" }
}
resource "aws_route_table_association" "tier" {
  for_each       = local.subnets
  subnet_id      = aws_subnet.tier[each.key].id
  route_table_id = aws_route_table.tier[each.value.tier].id
}
resource "aws_route" "internet" {
  route_table_id         = aws_route_table.tier["public"].id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.igw.id
}
resource "aws_eip" "nat" {
  count  = var.nat ? 1 : 0
  domain = "vpc"
  tags   = { Name = var.name }
}
resource "aws_nat_gateway" "app" {
  count         = var.nat ? 1 : 0
  allocation_id = aws_eip.nat[0].id
  subnet_id     = aws_subnet.tier["public-0"].id
  depends_on    = [aws_route.internet]
  tags          = { Name = var.name }
}
resource "aws_route" "app" {
  count                  = var.nat ? 1 : 0
  route_table_id         = aws_route_table.tier["app"].id
  destination_cidr_block = "0.0.0.0/0"
  nat_gateway_id         = aws_nat_gateway.app[0].id
}
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = aws_vpc.main.id
  service_name      = "com.amazonaws.${var.region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [aws_route_table.tier["app"].id]
  tags              = { Name = "${var.name}-s3" }
}
data "aws_ec2_managed_prefix_list" "cdn" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}
resource "aws_security_group" "tier" {
  description = "UAV service boundary for ${each.key}"
  for_each    = toset(["alb", "api", "worker", "broker", "postgres", "redis"])
  name        = "${var.name}-${each.key}"
  vpc_id      = aws_vpc.main.id
  tags        = { Name = "${var.name}-${each.key}" }
}
variable "private_origin" {
  type    = bool
  default = false
}
resource "aws_vpc_security_group_ingress_rule" "cdn" {
  security_group_id = aws_security_group.tier["alb"].id
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cdn.id
  ip_protocol       = "tcp"
  from_port         = var.private_origin ? 80 : 443
  to_port           = var.private_origin ? 80 : 443
  description       = "CloudFront origin only"
}
locals {
  # Each declared connection produces a matching rule at both ends.
  flows = merge({ alb-api = { src = "alb", dst = "api", port = 8000 } }, [for src in ["api", "worker"] : {
    for dst, port in { postgres = 5432, redis = 6379, broker = 1883 } : "${src}-${dst}" => { src = src, dst = dst, port = port }
  }]...)
}
resource "aws_vpc_security_group_ingress_rule" "flow" {
  for_each                     = local.flows
  security_group_id            = aws_security_group.tier[each.value.dst].id
  referenced_security_group_id = aws_security_group.tier[each.value.src].id
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
  description                  = each.key
}
resource "aws_vpc_security_group_egress_rule" "flow" {
  for_each                     = local.flows
  security_group_id            = aws_security_group.tier[each.value.src].id
  referenced_security_group_id = aws_security_group.tier[each.value.dst].id
  ip_protocol                  = "tcp"
  from_port                    = each.value.port
  to_port                      = each.value.port
  description                  = each.key
}
resource "aws_vpc_security_group_egress_rule" "https" {
  for_each          = toset(["api", "worker", "broker"])
  security_group_id = aws_security_group.tier[each.key].id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  description       = "HTTPS for ECR, S3, AWS APIs and package downloads"
}
output "id" { value = aws_vpc.main.id }
output "sg" { value = { for k, v in aws_security_group.tier : k => v.id } }
output "public" { value = [for i in range(2) : aws_subnet.tier["public-${i}"].id] }
output "app" {
  value      = [for i in range(2) : aws_subnet.tier["app-${i}"].id]
  depends_on = [aws_route.app, aws_route_table_association.tier, aws_vpc_security_group_egress_rule.https]
}
output "data" { value = [for i in range(2) : aws_subnet.tier["data-${i}"].id] }
