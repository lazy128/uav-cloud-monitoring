variable "aws_region" {
  description = "AWS region to deploy all resources."
  type        = string
  default     = "ap-southeast-2"
}

variable "project_name" {
  description = "Prefix for AWS resource names and tags."
  type        = string
  default     = "uav-v2"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,18}[a-z0-9]$", var.project_name)) && !strcontains(var.project_name, "--")
    error_message = "Use 3 to 20 lowercase letters, digits and single internal hyphens."
  }
}

variable "image_tag" {
  description = "Docker image tag pushed to Amazon ECR for uav-backend."
  type        = string
  validation {
    condition     = can(regex("^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}$", var.image_tag))
    error_message = "Supply the same existing ECR tag for both images."
  }
}

variable "ecs_cpu" {
  description = "Fargate task CPU units (256 = 0.25 vCPU)."
  type        = number
  default     = 256
}

variable "ecs_memory" {
  description = "Fargate task memory in MiB."
  type        = number
  default     = 512
}

variable "ecs_min_capacity" {
  description = "Minimum number of tasks for both API and Worker ECS services."
  type        = number
  default     = 2
}

variable "ecs_max_capacity" {
  description = "Maximum number of tasks for ECS Auto Scaling."
  type        = number
  default     = 5
}

variable "ecs_cpu_target" {
  description = "Target CPU utilization (%) for ECS Auto Scaling."
  type        = number
  default     = 45
}

variable "emqx_instance_type" {
  description = "EC2 instance type for EMQX MQTT broker."
  type        = string
  default     = "t3.small"
}

variable "rds_instance_class" {
  description = "RDS PostgreSQL instance class."
  type        = string
  default     = "db.t4g.micro"
}

variable "redis_node_type" {
  description = "ElastiCache Redis node type."
  type        = string
  default     = "cache.t4g.micro"
}


variable "safety_center_lat" {
  description = "Safety corridor center latitude."
  type        = number
  default     = 10.7725
}

variable "safety_center_lon" {
  description = "Safety corridor center longitude."
  type        = number
  default     = 106.6578
}

variable "safety_radius_km" {
  description = "Safety corridor radius in km."
  type        = number
  default     = 1.2
}
