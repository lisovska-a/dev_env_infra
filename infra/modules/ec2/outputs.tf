output "name" {
  value = aws_autoscaling_group.application.name
}

output "ami_id" {
  value = local.ami_id
}

output "instance_role_arn" {
  value = aws_iam_role.application.arn
}
