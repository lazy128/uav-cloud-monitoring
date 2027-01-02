data "aws_caller_identity" "current" {}
module "network" {
  source         = "./modules/network"
  name           = var.project_name
  nat            = true
  private_origin = local.private_origin
  region         = var.aws_region
}
