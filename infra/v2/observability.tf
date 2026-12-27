variable "alarm_email" {
  type        = string
  default     = null
  description = "Optional SNS subscription. The recipient must confirm."
}
resource "aws_sns_topic" "ops" {
  name = "${var.project_name}-ops"
}
resource "aws_sns_topic_subscription" "email" {
  count     = var.alarm_email == null ? 0 : 1
  topic_arn = aws_sns_topic.ops.arn
  protocol  = "email"
  endpoint  = var.alarm_email
}
locals {
  services = { api = aws_ecs_service.api.name, worker = aws_ecs_service.worker.name }
  signals = merge({
    target_5xx     = { ns = "AWS/ApplicationELB", metric = "HTTPCode_Target_5XX_Count", stat = "Sum", limit = 5, dims = { LoadBalancer = aws_lb.api.arn_suffix, TargetGroup = aws_lb_target_group.api.arn_suffix } }
    unhealthy      = { ns = "AWS/ApplicationELB", metric = "UnHealthyHostCount", stat = "Maximum", limit = 1, dims = { LoadBalancer = aws_lb.api.arn_suffix, TargetGroup = aws_lb_target_group.api.arn_suffix } }
    db_cpu         = { ns = "AWS/RDS", metric = "CPUUtilization", stat = "Average", limit = 80, dims = { DBInstanceIdentifier = aws_db_instance.postgres.identifier } }
    db_connections = { ns = "AWS/RDS", metric = "DatabaseConnections", stat = "Maximum", limit = 60, dims = { DBInstanceIdentifier = aws_db_instance.postgres.identifier } }
    }, [for key, service in local.services : {
      for metric in ["CPUUtilization", "MemoryUtilization"] : "${key}_${metric}" => { ns = "AWS/ECS", metric = metric, stat = "Average", limit = 80, dims = { ClusterName = aws_ecs_cluster.main.name, ServiceName = service } }
  }]...)
}
resource "aws_cloudwatch_metric_alarm" "service" {
  for_each            = local.signals
  alarm_name          = "${var.project_name}-${each.key}"
  namespace           = each.value.ns
  metric_name         = each.value.metric
  statistic           = each.value.stat
  period              = 60
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  comparison_operator = "GreaterThanOrEqualToThreshold"
  threshold           = each.value.limit
  dimensions          = each.value.dims
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.ops.arn]
  ok_actions          = [aws_sns_topic.ops.arn]
}
resource "aws_cloudwatch_dashboard" "ops" {
  dashboard_name = "${var.project_name}-ops"
  dashboard_body = jsonencode({ widgets = [for i, key in keys(local.signals) : {
    type       = "metric", x = (i % 2) * 12, y = floor(i / 2) * 6, width = 12, height = 6,
    properties = { region = var.aws_region, title = key, view = "timeSeries", annotations = { alarms = [aws_cloudwatch_metric_alarm.service[key].arn] } }
  }] })
}
variable "monthly_budget_usd" {
  type        = number
  default     = null
  description = "Optional tag-based notification threshold. Requires activated Project cost allocation tag."
}
resource "aws_budgets_budget" "monthly" {
  count        = var.monthly_budget_usd != null && var.alarm_email != null ? 1 : 0
  name         = "${var.project_name}-monthly"
  budget_type  = "COST"
  time_unit    = "MONTHLY"
  limit_amount = tostring(var.monthly_budget_usd)
  limit_unit   = "USD"
  cost_filter {
    name   = "TagKeyValue"
    values = [join("", ["user:Project$", var.project_name])]
  }
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.alarm_email]
  }
}
