# Generated once and retained in encrypted Terraform state, never in Git or outputs.
resource "random_password" "origin_header" {
  length  = 48
  special = false
}

module "cloudfront" {
  source = "../../modules/cloudfront"

  origin_dns_name = module.alb.dns_name
  origin_header   = random_password.origin_header.result
  name            = "cloudfront-dev"
}
