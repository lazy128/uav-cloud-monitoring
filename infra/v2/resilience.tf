variable "database_ha" {
  description = "RDS Multi-AZ with deletion protection and a final snapshot."
  type        = bool
  default     = false
}
variable "backup_days" {
  type    = number
  default = 7
  validation {
    condition     = var.backup_days >= 1 && var.backup_days <= 35 && floor(var.backup_days) == var.backup_days
    error_message = "Choose 1 to 35 whole days."
  }
}

resource "aws_cloudwatch_query_definition" "failures" {
  name            = "${var.project_name}/backend-errors"
  log_group_names = [aws_cloudwatch_log_group.api.name, aws_cloudwatch_log_group.worker.name]
  query_string    = <<-QUERY
    fields @timestamp, @logStream, @message
    | filter @message like /ERROR|Traceback|queue full| 5[0-9][0-9] /
    | sort @timestamp desc
    | limit 100
  QUERY
}
output "release_variables" {
  value = {
    UAV_REGION       = var.aws_region
    UAV_PROJECT      = var.project_name
    UAV_SITE_BUCKET  = aws_s3_bucket.frontend.bucket
    UAV_DISTRIBUTION = aws_cloudfront_distribution.main.id
    UAV_ROLE_ARN     = one(aws_iam_role.release[*].arn)
  }
}
