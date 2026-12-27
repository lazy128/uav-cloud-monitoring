resource "aws_secretsmanager_secret" "runtime" {
  for_each                = toset(["OPERATOR_TOKEN", "DATABASE_URL", "REDIS_URL", "MQTT_PASSWORD", "SIM_PASSWORD"])
  name_prefix             = "${var.project_name}/${each.key}-"
  description             = "Temporary v2 lab - metadata only"
  recovery_window_in_days = 0
}