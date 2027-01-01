resource "random_password" "operator" {
  length  = 48
  special = false
}
resource "random_password" "scoped" {
  for_each = toset(["PILOT_TOKEN", "ARCHIVIST_TOKEN"])
  length   = 48
  special  = false
}
locals {
  credentials = {
    REDIS_URL       = local.redis_url
    DATABASE_URL    = local.database_url
    MQTT_PASSWORD   = random_password.mqtt_backend_password.result
    OPERATOR_TOKEN  = random_password.operator.result
    SIM_PASSWORD    = random_password.mqtt_uav_password.result
    PILOT_TOKEN     = random_password.scoped["PILOT_TOKEN"].result
    ARCHIVIST_TOKEN = random_password.scoped["ARCHIVIST_TOKEN"].result
  }
  task_secrets = [for k in ["REDIS_URL", "DATABASE_URL", "MQTT_PASSWORD"] : { name = k, valueFrom = aws_secretsmanager_secret_version.runtime[k].arn }]
}
resource "aws_secretsmanager_secret" "runtime" {
  for_each                = toset(["REDIS_URL", "DATABASE_URL", "MQTT_PASSWORD", "OPERATOR_TOKEN", "PILOT_TOKEN", "ARCHIVIST_TOKEN", "SIM_PASSWORD"])
  name_prefix             = "${var.project_name}/${each.key}-"
  recovery_window_in_days = 7
}
resource "aws_secretsmanager_secret_version" "runtime" {
  for_each      = aws_secretsmanager_secret.runtime
  secret_id     = each.value.id
  secret_string = local.credentials[each.key]
}
resource "aws_iam_role_policy" "inject" {
  role = aws_iam_role.ecs_task_execution.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect   = "Allow", Action = "secretsmanager:GetSecretValue",
    Resource = [for k in ["REDIS_URL", "DATABASE_URL", "MQTT_PASSWORD", "OPERATOR_TOKEN", "PILOT_TOKEN", "ARCHIVIST_TOKEN"] : aws_secretsmanager_secret.runtime[k].arn]
  }] })
}
resource "aws_iam_role_policy" "broker" {
  role = aws_iam_role.ec2_emqx.id
  policy = jsonencode({ Version = "2012-10-17", Statement = [{
    Effect   = "Allow", Action = "secretsmanager:GetSecretValue",
    Resource = [for k in ["MQTT_PASSWORD", "SIM_PASSWORD"] : aws_secretsmanager_secret.runtime[k].arn]
  }] })
}
