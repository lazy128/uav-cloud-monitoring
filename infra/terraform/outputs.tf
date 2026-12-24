output "cloudfront_url" {
  description = "HTTPS URL for the UAV Monitoring web application."
  value       = "https://${aws_cloudfront_distribution.main.domain_name}"
}

output "cloudfront_distribution_id" {
  description = "CloudFront distribution ID for cache invalidation."
  value       = aws_cloudfront_distribution.main.id
}

output "alb_dns_name" {
  description = "DNS name of the backend API ALB (accessible only via CloudFront)."
  value       = aws_lb.api.dns_name
}

output "ecr_repository_url" {
  description = "Amazon ECR repository URL for uav-backend."
  value       = aws_ecr_repository.backend.repository_url
}

output "simulator_ecr_repository_url" {
  description = "Amazon ECR repository URL for uav-simulator."
  value       = aws_ecr_repository.simulator.repository_url
}

output "frontend_bucket_name" {
  description = "S3 bucket name for static frontend build."
  value       = aws_s3_bucket.frontend.bucket
}

output "flight_logs_bucket_name" {
  description = "S3 bucket name for permanent flight log archives."
  value       = aws_s3_bucket.flight_logs.bucket
}

output "emqx_instance_id" {
  description = "EC2 instance ID hosting EMQX and the on-cloud UAV simulator."
  value       = aws_instance.emqx.id
}
