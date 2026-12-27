resource "aws_sns_topic" "ops" {
  name = "${var.project_name}-ops"
}
locals {
  services = { api = "uav-backend-api", worker = "uav-backend-worker" }
  signals = merge({
    target_5xx     = { ns = "AWS/ApplicationELB", metric = "HTTPCode_Target_5XX_Count", stat = "Sum", limit = 5, dims = { LoadBalancer = aws_lb.api.arn_suffix, TargetGroup = aws_lb_target_group.api.arn_suffix } }
    unhealthy      = { ns = "AWS/ApplicationELB", metric = "UnHealthyHostCount", stat = "Maximum", limit = 1, dims = { LoadBalancer = aws_lb.api.arn_suffix, TargetGroup = aws_lb_target_group.api.arn_suffix } }
    db_cpu         = { ns = "AWS/RDS", metric = "CPUUtilization", stat = "Average", limit = 80, dims = { DBInstanceIdentifier = "${var.project_name}-pg" } }
    db_connections = { ns = "AWS/RDS", metric = "DatabaseConnections", stat = "Maximum", limit = 60, dims = { DBInstanceIdentifier = "${var.project_name}-pg" } }
    }, [for key, service in local.services : {
      for metric in ["CPUUtilization", "MemoryUtilization"] : "${key}_${metric}" => { ns = "AWS/ECS", metric = metric, stat = "Average", limit = 80, dims = { ClusterName = "${var.project_name}-cluster", ServiceName = service } }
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
