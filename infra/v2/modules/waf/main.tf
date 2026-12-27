terraform {
  required_providers {
    aws = { source = "hashicorp/aws" }
  }
}
variable "name" { type = string }
variable "enforce" { type = bool }
resource "aws_wafv2_web_acl" "edge" {
  name  = var.name
  scope = "CLOUDFRONT"
  default_action {
    allow {}
  }
  dynamic "rule" {
    for_each = { AWSManagedRulesCommonRuleSet = 10, AWSManagedRulesAmazonIpReputationList = 20, AWSManagedRulesSQLiRuleSet = 30 }
    content {
      name     = rule.key
      priority = rule.value
      override_action {
        dynamic "count" {
          for_each = var.enforce ? [] : [1]
          content {}
        }
        dynamic "none" {
          for_each = var.enforce ? [1] : []
          content {}
        }
      }
      statement {
        managed_rule_group_statement {
          name        = rule.key
          vendor_name = "AWS"
        }
      }
      visibility_config {
        cloudwatch_metrics_enabled = true
        metric_name                = rule.key
        sampled_requests_enabled   = false
      }
    }
  }
  rule {
    name     = "ApiPerIp"
    priority = 5
    action {
      dynamic "count" {
        for_each = var.enforce ? [] : [1]
        content {}
      }
      dynamic "block" {
        for_each = var.enforce ? [1] : []
        content {}
      }
    }
    statement {
      rate_based_statement {
        aggregate_key_type = "IP"
        limit              = 3000
        scope_down_statement {
          byte_match_statement {
            positional_constraint = "STARTS_WITH"
            search_string         = "/api/"
            field_to_match {
              uri_path {}
            }
            text_transformation {
              priority = 0
              type     = "LOWERCASE"
            }
          }
        }
      }
    }
    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "ApiPerIp"
      sampled_requests_enabled   = false
    }
  }
  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = var.name
    sampled_requests_enabled   = false
  }
}
resource "aws_cloudwatch_log_group" "logs" {
  name              = "aws-waf-logs-${var.name}"
  retention_in_days = 7
}
resource "aws_wafv2_web_acl_logging_configuration" "logs" {
  resource_arn            = aws_wafv2_web_acl.edge.arn
  log_destination_configs = [aws_cloudwatch_log_group.logs.arn]
  redacted_fields {
    single_header { name = "authorization" }
  }
  redacted_fields {
    single_header { name = "cookie" }
  }
  redacted_fields {
    query_string {}
  }
}
output "arn" { value = aws_wafv2_web_acl.edge.arn }
