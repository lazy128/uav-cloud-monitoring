module "network" {
  source = "../../infra/v2/modules/network"
  name   = var.project_name
  nat    = true
  region = var.aws_region
}
