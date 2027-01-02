# Only the private CloudFront → internal ALB hop uses HTTP.
resource "aws_cloudfront_vpc_origin" "api" {
  count      = local.private_origin ? 1 : 0
  depends_on = [aws_lb_listener_rule.cloudfront_verified]
  vpc_origin_endpoint_config {
    name                   = "${var.project_name}-origin"
    arn                    = aws_lb.api.arn
    http_port              = 80
    https_port             = 443
    origin_protocol_policy = "http-only"
    origin_ssl_protocols {
      items    = ["TLSv1.2"]
      quantity = 1
    }
  }
}
