output "asg_name" { value = aws_autoscaling_group.runner.name }
output "instance_role_arn" { value = aws_iam_role.runner.arn }
output "ami_id" { value = aws_launch_template.runner.image_id }
