mock_provider "aws" {
  mock_data "aws_availability_zones" {
    defaults = { names = ["ap-southeast-2a", "ap-southeast-2b"] }
  }
  mock_data "aws_route53_zone" { defaults = { name = "example.org." } }
  mock_data "aws_ec2_managed_prefix_list" { defaults = { id = "pl-12345678" } }
  mock_data "aws_caller_identity" { defaults = { account_id = "123456789012" } }
  mock_data "aws_ami" { defaults = { id = "ami-12345678" } }
  mock_data "aws_iam_policy_document" { defaults = { json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}" } }
}
mock_provider "aws" { alias = "global" }
mock_provider "random" {}
run "private_origin" {
  command = plan
  variables {
    zone_id   = null
    image_tag = "test"
  }
  assert {
    condition     = aws_lb.api.internal && aws_lb_listener.https.port == 80 && length(aws_route53_record.origin) == 0 && length(aws_acm_certificate.origin) == 0 && length(aws_cloudfront_vpc_origin.api) == 1 && aws_lb_listener.https.default_action[0].fixed_response[0].status_code == "403"
    error_message = "The domain-free mode must use an internal, guarded ALB without DNS records."
  }
}
run "production_db" {
  command = plan
  variables {
    zone_id     = "ZEXAMPLE"
    image_tag   = "test"
    database_ha = true
    backup_days = 14
  }
  assert {
    condition     = aws_db_instance.postgres.multi_az && aws_db_instance.postgres.deletion_protection && !aws_db_instance.postgres.skip_final_snapshot && aws_db_instance.postgres.backup_retention_period == 14
    error_message = "Expected protected Multi-AZ database."
  }
}
run "stack" {
  command = plan
  variables {
    zone_id   = "ZEXAMPLE"
    image_tag = "test"
  }
  assert {
    condition     = aws_lb_listener.https.port == 443 && aws_lb_listener.https.protocol == "HTTPS" && aws_lb_listener.https.default_action[0].fixed_response[0].status_code == "403"
    error_message = "Origin listener must reject requests by default."
  }
  assert {
    condition     = !aws_ecs_service.api.network_configuration[0].assign_public_ip && !aws_ecs_service.worker.network_configuration[0].assign_public_ip && !aws_instance.emqx.associate_public_ip_address && !aws_db_instance.postgres.publicly_accessible
    error_message = "No public workload addresses."
  }
  assert {
    condition     = length(aws_cloudwatch_metric_alarm.service) == 8 && length(aws_secretsmanager_secret.runtime) == 7 && length(aws_iam_role.release) == 0 && length(aws_sns_topic_subscription.email) == 0
    error_message = "Check alarm, secret and opt-in settings."
  }
}
