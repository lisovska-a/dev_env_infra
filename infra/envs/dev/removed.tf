# Compatibility for an environment created before ECR got a separate state.
# Never delete its images merely because ownership moved to the bootstrap root.
removed {
  from = module.ecr
  lifecycle {
    destroy = false
  }
}
