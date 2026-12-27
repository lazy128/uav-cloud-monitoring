data "aws_caller_identity" "current" {}
module "network" {
  source = "./modules/network"
  name   = var.project_name
  nat    = true
  region = var.aws_region
}
