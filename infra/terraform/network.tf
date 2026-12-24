data "aws_caller_identity" "current" {}

data "aws_vpc" "default" {
  default = true
}

data "aws_subnets" "default" {
  filter {
    name   = "vpc-id"
    values = [data.aws_vpc.default.id]
  }

  filter {
    name   = "default-for-az"
    values = ["true"]
  }
}

data "aws_route_table" "default" {
  vpc_id = data.aws_vpc.default.id

  filter {
    name   = "association.main"
    values = ["true"]
  }
}

data "aws_ec2_managed_prefix_list" "cloudfront" {
  name = "com.amazonaws.global.cloudfront.origin-facing"
}

# Free Gateway VPC Endpoint so ECS -> S3 traffic stays on AWS internal backbone
resource "aws_vpc_endpoint" "s3" {
  vpc_id            = data.aws_vpc.default.id
  service_name      = "com.amazonaws.${var.aws_region}.s3"
  vpc_endpoint_type = "Gateway"
  route_table_ids   = [data.aws_route_table.default.id]

  tags = {
    Name = "${var.project_name}-s3-endpoint"
  }
}

# 1. ALB Security Group: HTTP 80 ONLY from CloudFront edge servers
resource "aws_security_group" "alb" {
  name        = "${var.project_name}-sg-alb"
  description = "Allow HTTP 80 only from CloudFront origin-facing IPs"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description     = "HTTP from CloudFront"
    from_port       = 80
    to_port         = 80
    protocol        = "tcp"
    prefix_list_ids = [data.aws_ec2_managed_prefix_list.cloudfront.id]
  }

  egress {
    description = "Outbound to VPC"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.project_name}-sg-alb"
  }
}

# 2. ECS API Security Group: Port 8000 ONLY from ALB
resource "aws_security_group" "ecs_api" {
  name        = "${var.project_name}-sg-ecs-api"
  description = "Allow port 8000 only from ALB"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description     = "FastAPI HTTP from ALB"
    from_port       = 8000
    to_port         = 8000
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }

  egress {
    description = "Outbound for ECR, S3 endpoint, RDS, Redis, EMQX"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.project_name}-sg-ecs-api"
  }
}

# 3. ECS Worker Security Group: Zero inbound rules allowed
resource "aws_security_group" "ecs_worker" {
  name        = "${var.project_name}-sg-ecs-worker"
  description = "No inbound traffic allowed; outbound only"
  vpc_id      = data.aws_vpc.default.id

  egress {
    description = "Outbound for ECR, RDS, Redis, EMQX"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.project_name}-sg-ecs-worker"
  }
}

# 4. EC2 EMQX Security Group: 1883 internal from ECS, 8883 TLS only from allowed simulator CIDRs
resource "aws_security_group" "ec2_emqx" {
  name        = "${var.project_name}-sg-ec2-emqx"
  description = "EMQX internal 1883 from ECS and external 8883 TLS from simulator IP"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description     = "Internal MQTT from ECS API and Worker"
    from_port       = 1883
    to_port         = 1883
    protocol        = "tcp"
    security_groups = [aws_security_group.ecs_api.id, aws_security_group.ecs_worker.id]
  }

  dynamic "ingress" {
    for_each = length(var.simulator_allowed_cidrs) > 0 ? [1] : []
    content {
      description = "External MQTT TLS from allowed simulator IP"
      from_port   = 8883
      to_port     = 8883
      protocol    = "tcp"
      cidr_blocks = var.simulator_allowed_cidrs
    }
  }

  egress {
    description = "Outbound for Docker Hub pull and OS updates"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = {
    Name = "${var.project_name}-sg-ec2-emqx"
  }
}

# 5. Data Tier Security Group: RDS (5432) and ElastiCache (6379) ONLY from ECS
resource "aws_security_group" "data" {
  name        = "${var.project_name}-sg-data"
  description = "Allow PostgreSQL 5432 and Redis 6379 only from ECS services"
  vpc_id      = data.aws_vpc.default.id

  ingress {
    description     = "PostgreSQL from ECS API and Worker"
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.ecs_api.id, aws_security_group.ecs_worker.id]
  }

  ingress {
    description     = "Redis TLS from ECS API and Worker"
    from_port       = 6379
    to_port         = 6379
    protocol        = "tcp"
    security_groups = [aws_security_group.ecs_api.id, aws_security_group.ecs_worker.id]
  }

  tags = {
    Name = "${var.project_name}-sg-data"
  }
}
