# Reuse the account-level GitHub provider. Opt in only after protecting main.
variable "github_provider_arn" {
  type    = string
  default = null
}
resource "aws_iam_role" "release" {
  count = var.github_provider_arn == null ? 0 : 1
  name  = "${var.project_name}-release"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Federated = var.github_provider_arn }
      Action    = "sts:AssumeRoleWithWebIdentity"
      Condition = { StringEquals = {
        "token.actions.githubusercontent.com:aud" = "sts.amazonaws.com"
        "token.actions.githubusercontent.com:sub" = "repo:lazy128@218380168/uav-cloud-monitoring@1509778203:ref:refs/heads/main"
      } }
    }]
  })
}
resource "aws_iam_role_policy" "release" {
  count = length(aws_iam_role.release)
  role  = aws_iam_role.release[0].id
  policy = jsonencode({ Version = "2012-10-17", Statement = [
    { Effect = "Allow", Action = ["ecr:GetAuthorizationToken", "ecs:DescribeTaskDefinition", "ecs:RegisterTaskDefinition"], Resource = "*" },
    { Effect = "Allow", Action = ["ecr:BatchCheckLayerAvailability", "ecr:CompleteLayerUpload", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart", "ecr:PutImage", "ecr:DescribeImages", "ecr:BatchGetImage"], Resource = aws_ecr_repository.backend.arn },
    { Effect = "Allow", Action = ["ecs:DescribeServices", "ecs:UpdateService"], Resource = [aws_ecs_service.api.id, aws_ecs_service.worker.id] },
    { Effect = "Allow", Action = "iam:PassRole", Resource = [aws_iam_role.ecs_backend_task.arn, aws_iam_role.ecs_task_execution.arn], Condition = { StringEquals = { "iam:PassedToService" = "ecs-tasks.amazonaws.com" } } },
    { Effect = "Allow", Action = "s3:ListBucket", Resource = aws_s3_bucket.frontend.arn },
    { Effect = "Allow", Action = ["s3:PutObject", "s3:GetObject"], Resource = "${aws_s3_bucket.frontend.arn}/*" },
    { Effect = "Allow", Action = ["cloudfront:CreateInvalidation", "cloudfront:GetDistribution", "cloudfront:GetInvalidation"], Resource = aws_cloudfront_distribution.main.arn }
  ] })
}
output "release_role" { value = one(aws_iam_role.release[*].arn) }
