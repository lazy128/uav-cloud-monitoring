provider "aws" {
  alias  = "global"
  region = "us-east-1"
  default_tags { tags = { Project = var.project_name, ManagedBy = "terraform" } }
}
module "waf" {
  source    = "./modules/waf"
  name      = var.project_name
  enforce   = var.waf_enforce
  providers = { aws = aws.global }
}
variable "waf_enforce" {
  type    = bool
  default = false
}
variable "zone_id" {
  type        = string
  description = "Public Route 53 zone ID, or explicit null for a private CloudFront VPC origin"
}
locals { private_origin = var.zone_id == null }
data "aws_route53_zone" "origin" {
  count   = local.private_origin ? 0 : 1
  zone_id = var.zone_id
}
locals { origin = local.private_origin ? null : "${var.project_name}-origin.${trimsuffix(data.aws_route53_zone.origin[0].name, ".")}" }
resource "aws_acm_certificate" "origin" {
  count             = local.private_origin ? 0 : 1
  domain_name       = local.origin
  validation_method = "DNS"
  lifecycle { create_before_destroy = true }
}
resource "aws_route53_record" "validation" {
  count   = local.private_origin ? 0 : 1
  zone_id = var.zone_id
  name    = one(aws_acm_certificate.origin[0].domain_validation_options).resource_record_name
  type    = one(aws_acm_certificate.origin[0].domain_validation_options).resource_record_type
  records = [one(aws_acm_certificate.origin[0].domain_validation_options).resource_record_value]
  ttl     = 60
}
resource "aws_acm_certificate_validation" "origin" {
  count                   = local.private_origin ? 0 : 1
  certificate_arn         = aws_acm_certificate.origin[0].arn
  validation_record_fqdns = [aws_route53_record.validation[0].fqdn]
}
resource "aws_route53_record" "origin" {
  count   = local.private_origin ? 0 : 1
  zone_id = var.zone_id
  name    = local.origin
  type    = "A"
  alias {
    name                   = aws_lb.api.dns_name
    zone_id                = aws_lb.api.zone_id
    evaluate_target_health = false
  }
}
resource "aws_cloudfront_function" "spa" {
  name    = "${var.project_name}-spa"
  runtime = "cloudfront-js-2.0"
  comment = "Rewrite frontend routes only. Keep API status and response body."
  publish = true
  code    = <<-JS
 function handler(event) {
   var r = event.request;
   if (r.uri.indexOf('.') === -1) r.uri = '/index.html';
   return r;
 }
 JS
}
