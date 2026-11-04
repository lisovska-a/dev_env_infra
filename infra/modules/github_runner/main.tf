resource "aws_security_group" "runner" {
  name        = "github-runner-dev"
  description = "Private GitHub runner; no inbound connections"
  vpc_id      = var.vpc_id
  tags        = { Name = "github-runner-dev" }
}
resource "aws_vpc_security_group_egress_rule" "runner" {
  security_group_id = aws_security_group.runner.id
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}
resource "aws_vpc_security_group_ingress_rule" "endpoints" {
  count                        = var.enable_interface_endpoints ? 1 : 0
  security_group_id            = var.endpoint_security_group_id
  referenced_security_group_id = aws_security_group.runner.id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  description                  = "HTTPS from GitHub runner"
}
resource "aws_launch_template" "runner" {
  name                   = "github-runner-dev"
  image_id               = var.ami_id != null ? var.ami_id : data.aws_ami.ubuntu[0].id
  instance_type          = "t3.micro"
  update_default_version = true
  user_data = base64encode(templatefile("${path.module}/../../templates/github-runner-user-data.sh.tftpl", {
    aws_region           = var.aws_region
    github_repository    = var.github_repository
    token_parameter_name = var.token_parameter_name
    registration_script  = file("${path.module}/../../templates/register-github-runner.py")
  }))
  iam_instance_profile { name = aws_iam_instance_profile.runner.name }
  network_interfaces {
    associate_public_ip_address = false
    delete_on_termination       = true
    security_groups             = [aws_security_group.runner.id]
  }
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }
  block_device_mappings {
    device_name = "/dev/sda1"
    ebs {
      volume_type           = "gp3"
      volume_size           = 30
      encrypted             = true
      delete_on_termination = true
    }
  }
  tag_specifications {
    resource_type = "instance"
    tags          = { Name = "github-runner-dev" }
  }
  tags = { Name = "github-runner-dev" }
}
resource "aws_autoscaling_group" "runner" {
  name                = "github-runner-dev"
  min_size            = 1
  desired_capacity    = 1
  max_size            = 1
  vpc_zone_identifier = var.private_subnet_ids
  health_check_type   = "EC2"
  launch_template {
    id      = aws_launch_template.runner.id
    version = aws_launch_template.runner.latest_version
  }
  instance_refresh {
    strategy = "Rolling"
    preferences {
      min_healthy_percentage = 0
      max_healthy_percentage = 100
      instance_warmup        = 300
    }
  }
  tag {
    key                 = "Name"
    value               = "github-runner-dev"
    propagate_at_launch = true
  }
  depends_on = [aws_iam_role_policy.runner, aws_vpc_security_group_ingress_rule.endpoints, aws_vpc_security_group_egress_rule.runner]
}
