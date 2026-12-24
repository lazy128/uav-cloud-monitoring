data "aws_iam_policy_document" "ecs_assume_role" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ecs_task_execution" {
  name               = "${var.project_name}-ecs-execution-role"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume_role.json
}

resource "aws_iam_role_policy_attachment" "ecs_task_execution" {
  role       = aws_iam_role.ecs_task_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role" "ecs_backend_task" {
  name               = "${var.project_name}-ecs-backend-task-role"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume_role.json
}

data "aws_iam_policy_document" "backend_s3_access" {
  statement {
    sid       = "ListFlightLogsBucket"
    effect    = "Allow"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.flight_logs.arn]
  }

  statement {
    sid       = "ReadWriteFlightLogsObjects"
    effect    = "Allow"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.flight_logs.arn}/*"]
  }
}

resource "aws_iam_role_policy" "backend_s3_access" {
  name   = "${var.project_name}-s3-flight-logs"
  role   = aws_iam_role.ecs_backend_task.id
  policy = data.aws_iam_policy_document.backend_s3_access.json
}

# --- EC2 EMQX + Simulator Role (AWS SSM + Read ECR) ---

data "aws_iam_policy_document" "ec2_assume_role" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ec2_emqx" {
  name               = "${var.project_name}-ec2-emqx-role"
  assume_role_policy = data.aws_iam_policy_document.ec2_assume_role.json
}

resource "aws_iam_role_policy_attachment" "ec2_emqx_ssm" {
  role       = aws_iam_role.ec2_emqx.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy_attachment" "ec2_emqx_ecr" {
  role       = aws_iam_role.ec2_emqx.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly"
}

resource "aws_iam_instance_profile" "ec2_emqx" {
  name = "${var.project_name}-ec2-emqx-profile"
  role = aws_iam_role.ec2_emqx.name
}
