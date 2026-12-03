# Questions to revisit

- AWS credential profiles: how `AWS_PROFILE=bootstrap` differs from the
  `bootstrap-process-dev` credential-process adapter, how temporary credentials
  reach Terraform, and when `terraform-dev` assumes the deployment role.
  Deferred while building the VPC.

+ do we save hcl in code repo? + how it works when tf runs in pipeline I suppose we can either init tf each time or use lock?


“How does a Docker image built locally get published to ECR, pulled by private EC2 during bootstrap, and kept running across container restarts and ASG instance replacement?”
- GitHub runner: compare fine-grained PAT registration with a GitHub App;
  understand the stored PAT vs one-hour registration token vs runner credentials,
  PAT rotation on rebuild, and the implications of Docker/instance-role access.
