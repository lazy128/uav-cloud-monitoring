mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = { names = ["ap-southeast-2a", "ap-southeast-2b"] }
  }
  mock_data "aws_ec2_managed_prefix_list" {
    defaults = { id = "pl-12345678" }
  }
}
run "network" {
  command = plan
  module { source = "./modules/network" }
  variables {
    name   = "unit"
    region = "ap-southeast-2"
    nat    = true
  }
  assert {
    condition     = length(aws_subnet.tier) == 6 && alltrue([for s in aws_subnet.tier : !s.map_public_ip_on_launch])
    error_message = "Two AZs with three subnet tiers and no automatic public IPs are required."
  }
  assert {
    condition     = length(local.flows) == 7 && local.flows["alb-api"].port == 8000 && alltrue([for f in local.flows : f.dst != "worker"])
    error_message = "Only ALB to API and API/worker to data and MQTT are allowed."
  }
  assert {
    condition     = alltrue([for rule in aws_vpc_security_group_egress_rule.https : rule.from_port == 443 && rule.to_port == 443 && rule.ip_protocol == "tcp"]) && aws_vpc_security_group_ingress_rule.cdn.from_port == 443
    error_message = "Check HTTPS and CloudFront origin policy."
  }
}
