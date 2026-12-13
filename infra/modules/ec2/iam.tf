resource "aws_iam_role" "application" {
  name = var.instance_role_name
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ec2.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
  tags = { Name = var.instance_role_name }
}

resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.application.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy" "ecr_pull" {
  name = "app-image-pull-dev"
  role = aws_iam_role.application.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "ecr:GetAuthorizationToken"
        Resource = "*"
      },
      {
        Effect = "Allow"
        Action = [
          "ecr:BatchCheckLayerAvailability",
          "ecr:GetDownloadUrlForLayer",
          "ecr:BatchGetImage"
        ]
        Resource = var.repository_arn
      }
    ]
  })
}

resource "aws_iam_instance_profile" "application" {
  name = var.instance_role_name
  role = aws_iam_role.application.name
  tags = { Name = var.instance_role_name }
}

resource "aws_iam_role_policy" "database_secret" {
  name = "app-database-secret-dev"
  role = aws_iam_role.application.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect   = "Allow"
        Action   = "secretsmanager:GetSecretValue"
        Resource = var.database_secret_arn
      },
      {
        # ManagedInstanceCore grants parameter reads on *. The backend uses
        # Secrets Manager only; deny every Parameter Store retrieval API,
        # including history and recursive parent-path reads of the runner PAT.
        Sid      = "DenyParameterStoreReads"
        Effect   = "Deny"
        Action   = "ssm:GetParameter*"
        Resource = "*"
      }
    ]
  })
}
