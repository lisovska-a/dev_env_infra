locals {
  ami_id = var.ami_id != null ? var.ami_id : data.aws_ami.ubuntu[0].id
}

resource "aws_launch_template" "application" {
  name                   = "app-dev"
  image_id               = local.ami_id
  instance_type          = "t3.micro"
  update_default_version = true
  user_data              = base64encode(var.user_data)

  iam_instance_profile {
    name = aws_iam_instance_profile.application.name
  }

  network_interfaces {
    associate_public_ip_address = false
    delete_on_termination       = true
    security_groups             = [var.app_security_group_id]
  }

  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
    # Docker's bridge adds a network hop; the AWS SDK needs instance-role credentials.
    http_put_response_hop_limit = 2
    instance_metadata_tags      = "disabled"
  }

  block_device_mappings {
    device_name = "/dev/sda1"
    ebs {
      volume_type           = "gp3"
      volume_size           = 12
      encrypted             = true
      delete_on_termination = true
    }
  }

  tag_specifications {
    resource_type = "instance"
    tags = {
      Name        = "app-dev"
      Environment = "dev"
      Project     = "dev_env_infra"
      ManagedBy   = "Terraform"
    }
  }

  tag_specifications {
    resource_type = "volume"
    tags = {
      Name        = "app-root-dev"
      Environment = "dev"
      Project     = "dev_env_infra"
      ManagedBy   = "Terraform"
    }
  }

  tags = { Name = "app-dev" }
}

resource "aws_autoscaling_group" "application" {
  name                      = "app-dev"
  min_size                  = 1
  desired_capacity          = 1
  max_size                  = 1
  vpc_zone_identifier       = var.private_subnet_ids
  target_group_arns         = [var.target_group_arn]
  health_check_type         = "ELB"
  health_check_grace_period = 900
  wait_for_capacity_timeout = "20m"
  wait_for_elb_capacity     = 1

  launch_template {
    id      = aws_launch_template.application.id
    version = aws_launch_template.application.latest_version
  }

  instance_refresh {
    strategy = "Rolling"
    preferences {
      min_healthy_percentage = 0
      max_healthy_percentage = 100
      instance_warmup        = 180
      skip_matching          = true
    }
  }

  dynamic "tag" {
    for_each = {
      Name        = "app-dev"
      Environment = "dev"
      Project     = "dev_env_infra"
      ManagedBy   = "Terraform"
    }
    content {
      key                 = tag.key
      value               = tag.value
      propagate_at_launch = true
    }
  }

  depends_on = [aws_iam_role_policy_attachment.ssm, aws_iam_role_policy.ecr_pull, aws_iam_role_policy.database_secret]
}
