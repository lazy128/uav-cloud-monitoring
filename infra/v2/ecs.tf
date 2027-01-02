locals {
  backend_image_uri = "${aws_ecr_repository.backend.repository_url}:${var.image_tag}"
  redis_url         = "rediss://:${random_password.redis_auth.result}@${aws_elasticache_replication_group.redis.primary_endpoint_address}:6379/0"
  database_url      = "postgresql://${aws_db_instance.postgres.username}:${random_password.rds_password.result}@${aws_db_instance.postgres.endpoint}/${aws_db_instance.postgres.db_name}?sslmode=require"

  common_backend_env = [
    { name = "BACKEND_PORT", value = "8000" },
    { name = "UAV_LATEST_TTL_SECONDS", value = "45" },
    { name = "UAV_FLEET_TTL_SECONDS", value = "45" },
    { name = "TIMESCALEDB_ENABLED", value = "true" },
    { name = "TIMESCALEDB_AUTO_INIT_SCHEMA", value = "true" },
    { name = "S3_BUCKET", value = aws_s3_bucket.flight_logs.bucket },
    { name = "S3_REGION", value = var.aws_region },
    { name = "S3_ENDPOINT_URL", value = "" },
    { name = "S3_AUTO_CREATE_BUCKET", value = "false" },
    { name = "MQTT_BROKER_HOST", value = aws_instance.emqx.private_ip },
    { name = "MQTT_BROKER_PORT", value = "1883" },
    { name = "MQTT_TLS_ENABLED", value = "false" },
    { name = "MQTT_USERNAME", value = "uav-backend" },
    { name = "SAFETY_CENTER_LAT", value = tostring(var.safety_center_lat) },
    { name = "SAFETY_CENTER_LON", value = tostring(var.safety_center_lon) },
    { name = "SAFETY_RADIUS_KM", value = tostring(var.safety_radius_km) },
  ]
}

# --- Application Load Balancer for Backend API ---

resource "aws_lb" "api" {
  name                       = "${var.project_name}-alb"
  drop_invalid_header_fields = true
  internal                   = local.private_origin
  load_balancer_type         = "application"
  security_groups            = [module.network.sg["alb"]]
  subnets                    = local.private_origin ? module.network.app : module.network.public

  tags = {
    Name = "${var.project_name}-api-alb"
  }
}

resource "aws_lb_target_group" "api" {
  name                 = "${var.project_name}-tg"
  port                 = 8000
  protocol             = "HTTP"
  vpc_id               = module.network.id
  target_type          = "ip"
  deregistration_delay = local.private_origin ? 30 : 300

  health_check {
    path                = "/health/ready"
    healthy_threshold   = 2
    unhealthy_threshold = 3
    interval            = 15
    timeout             = 5
    matcher             = "200"
  }
}

resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.api.arn
  port              = local.private_origin ? 80 : 443
  protocol          = local.private_origin ? "HTTP" : "HTTPS"
  ssl_policy        = local.private_origin ? null : "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = local.private_origin ? null : aws_acm_certificate_validation.origin[0].certificate_arn

  # Reject any direct request not carrying CloudFront X-Origin-Verify secret header
  default_action {
    type = "fixed-response"

    fixed_response {
      content_type = "text/plain"
      message_body = "Forbidden"
      status_code  = "403"
    }
  }
}

resource "aws_lb_listener_rule" "cloudfront_verified" {
  listener_arn = aws_lb_listener.https.arn
  priority     = 10

  action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.api.arn
  }

  condition {
    http_header {
      http_header_name = "X-Origin-Verify"
      values           = [random_password.origin_verify.result]
    }
  }
}

# --- CloudWatch Log Groups ---

resource "aws_cloudwatch_log_group" "api" {
  name              = "/ecs/${var.project_name}-backend-api"
  retention_in_days = 7
}

resource "aws_cloudwatch_log_group" "worker" {
  name              = "/ecs/${var.project_name}-backend-worker"
  retention_in_days = 7
}

# --- ECS Cluster & Task Definitions ---

resource "aws_ecs_cluster" "main" {
  name = "${var.project_name}-cluster"
}

resource "aws_ecs_task_definition" "api" {
  family                   = "${var.project_name}-backend-api"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = tostring(var.ecs_cpu)
  memory                   = tostring(var.ecs_memory)
  execution_role_arn       = aws_iam_role.ecs_task_execution.arn
  task_role_arn            = aws_iam_role.ecs_backend_task.arn

  container_definitions = jsonencode([
    {
      name                   = "backend-api"
      secrets                = concat(local.task_secrets, [for k in ["OPERATOR_TOKEN", "PILOT_TOKEN", "ARCHIVIST_TOKEN"] : { name = k, valueFrom = aws_secretsmanager_secret_version.runtime[k].arn }])
      image                  = local.backend_image_uri
      readonlyRootFilesystem = true
      essential              = true
      portMappings = [
        { containerPort = 8000, protocol = "tcp" }
      ]
      environment = concat(local.common_backend_env, [
        { name = "BACKEND_MODE", value = "api" },
        { name = "REQUIRE_OPERATOR", value = "true" },
      ])
      healthCheck = {
        command     = ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=3)\""]
        interval    = 15
        timeout     = 5
        retries     = 3
        startPeriod = 15
      }
      stopTimeout = 30
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.api.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "ecs"
        }
      }
    }
  ])
}

resource "aws_ecs_task_definition" "worker" {
  family                   = "${var.project_name}-backend-worker"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = tostring(var.ecs_cpu)
  memory                   = tostring(var.ecs_memory)
  execution_role_arn       = aws_iam_role.ecs_task_execution.arn
  task_role_arn            = aws_iam_role.ecs_backend_task.arn

  container_definitions = jsonencode([
    {
      name                   = "backend-worker"
      secrets                = local.task_secrets
      image                  = local.backend_image_uri
      command                = ["python", "-m", "app.worker"]
      readonlyRootFilesystem = true
      essential              = true
      portMappings = [
        { containerPort = 8000, protocol = "tcp" }
      ]
      environment = concat(local.common_backend_env, [
        { name = "BACKEND_MODE", value = "worker" },
        { name = "COORDINATOR_ENABLED", value = "true" },
        { name = "MQTT_TOPIC_TELEMETRY", value = "$share/workers/uav/+/telemetry" },
        { name = "MQTT_TOPIC_STATUS", value = "$share/workers/uav/+/status" },
      ])
      healthCheck = {
        command     = ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=3)\""]
        interval    = 15
        timeout     = 5
        retries     = 3
        startPeriod = 15
      }
      stopTimeout = 30
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.worker.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "ecs"
        }
      }
    }
  ])
}

# --- ECS Services (min = 2 across Multi-AZ) ---

resource "aws_ecs_service" "api" {
  name            = "uav-backend-api"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.api.arn
  desired_count   = var.ecs_min_capacity
  launch_type     = "FARGATE"

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  network_configuration {
    subnets          = module.network.app
    security_groups  = [module.network.sg["api"]]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.api.arn
    container_name   = "backend-api"
    container_port   = 8000
  }

  depends_on = [aws_lb_listener_rule.cloudfront_verified, aws_iam_role_policy.inject, aws_iam_role_policy_attachment.ecs_task_execution, aws_iam_role_policy.backend_s3_access]

  lifecycle {
    ignore_changes = [desired_count]
  }
}

resource "aws_ecs_service" "worker" {
  depends_on      = [aws_iam_role_policy.inject, aws_iam_role_policy_attachment.ecs_task_execution, aws_iam_role_policy.backend_s3_access]
  name            = "uav-backend-worker"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.worker.arn
  desired_count   = var.ecs_min_capacity
  launch_type     = "FARGATE"

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  network_configuration {
    subnets          = module.network.app
    security_groups  = [module.network.sg["worker"]]
    assign_public_ip = false
  }

  lifecycle {
    ignore_changes = [desired_count]
  }
}

# --- Application Auto Scaling (Elasticity: 2 -> 5 tasks on configured CPU target) ---

resource "aws_appautoscaling_target" "api" {
  max_capacity       = var.ecs_max_capacity
  min_capacity       = var.ecs_min_capacity
  resource_id        = "service/${aws_ecs_cluster.main.name}/${aws_ecs_service.api.name}"
  scalable_dimension = "ecs:service:DesiredCount"
  service_namespace  = "ecs"
}

resource "aws_appautoscaling_policy" "api_cpu" {
  name               = "${var.project_name}-api-cpu-scaling"
  policy_type        = "TargetTrackingScaling"
  resource_id        = aws_appautoscaling_target.api.resource_id
  scalable_dimension = aws_appautoscaling_target.api.scalable_dimension
  service_namespace  = aws_appautoscaling_target.api.service_namespace

  target_tracking_scaling_policy_configuration {
    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
    target_value       = var.ecs_cpu_target
    scale_in_cooldown  = 120
    scale_out_cooldown = 60
  }
}

resource "aws_appautoscaling_target" "worker" {
  max_capacity       = var.ecs_max_capacity
  min_capacity       = var.ecs_min_capacity
  resource_id        = "service/${aws_ecs_cluster.main.name}/${aws_ecs_service.worker.name}"
  scalable_dimension = "ecs:service:DesiredCount"
  service_namespace  = "ecs"
}

resource "aws_appautoscaling_policy" "worker_cpu" {
  name               = "${var.project_name}-worker-cpu-scaling"
  policy_type        = "TargetTrackingScaling"
  resource_id        = aws_appautoscaling_target.worker.resource_id
  scalable_dimension = aws_appautoscaling_target.worker.scalable_dimension
  service_namespace  = aws_appautoscaling_target.worker.service_namespace

  target_tracking_scaling_policy_configuration {
    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
    target_value       = var.ecs_cpu_target
    scale_in_cooldown  = 120
    scale_out_cooldown = 60
  }
}
