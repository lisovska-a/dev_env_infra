output "dns_name" {
  value = aws_lb.application.dns_name
}

output "target_group_arn" {
  value = aws_lb_target_group.application.arn

  # ASG capacity checks need a listener using this target group and working SGs.
  # Keep readiness here rather than deferring every data lookup in the EC2 module.
  depends_on = [
    aws_lb_listener_rule.cloudfront,
    aws_vpc_security_group_ingress_rule.http,
    aws_vpc_security_group_egress_rule.application,
    aws_vpc_security_group_ingress_rule.application_from_alb,
  ]
}
