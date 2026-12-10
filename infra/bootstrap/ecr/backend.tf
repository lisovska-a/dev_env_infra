terraform {
  required_version = ">= 1.10"

  backend "s3" {
    bucket       = "terraform-state-dev-432649419320"
    key          = "bootstrap/ecr.tfstate"
    region       = "us-east-1"
    use_lockfile = true
  }
}
