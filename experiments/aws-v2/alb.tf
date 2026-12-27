resource "aws_lb" "api" {
  depends_on                 = [module.network]
  name                       = "${var.project_name}-alb"
  drop_invalid_header_fields = true
  internal                   = false
  load_balancer_type         = "application"
  security_groups            = [module.network.sg["alb"]]
  subnets                    = module.network.public

  tags = {
    Name = "${var.project_name}-api-alb"
  }
}

resource "aws_lb_target_group" "api" {
  name        = "${var.project_name}-tg"
  port        = 8000
  protocol    = "HTTP"
  vpc_id      = module.network.id
  target_type = "ip"

  health_check {
    path                = "/health/ready"
    healthy_threshold   = 2
    unhealthy_threshold = 3
    interval            = 15
    timeout             = 5
    matcher             = "200"
  }
}
