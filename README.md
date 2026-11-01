# dev_env_infra

Bootstrap and remote Terraform backend for the dev environment.

## Bootstrap

The script creates the `terraform-state-dev-432649419320` S3 bucket and `terraform-deploy-dev` in
account `432649419320`.

Before running:

- Authenticate as `BootstrapUser` using `aws login --profile bootstrap`.
- Install Terraform 1.10 or newer.
- Attach `SignInLocalDevelopmentAccess`, `PetProjectBootstrap`, and
  `PetProjectAssumeTerraformRole` to that user, as discussed during account setup.
- Set the bucket ARN in `PetProjectBootstrap` to `arn:aws:s3:::terraform-state-dev-432649419320`.
- Update the role ARN in both your bootstrap and assume-role policies to
  `arn:aws:iam::432649419320:role/terraform-deploy-dev`. Your existing policy names
  can remain unchanged; descriptive replacements would be `bootstrap-dev` and
  `assume-terraform-dev` if you recreate those policies. Keep using the existing
  `BootstrapUser` and its `bootstrap` login profile.
- Choose an AWS region. The example below uses `eu-central-1`; use your intended
  region consistently. Alternatively, omit `AWS_REGION` to use the profile's region.

```bash
AWS_PROFILE=bootstrap AWS_REGION=eu-central-1 bash scripts/bootstrap.sh
```

The script can be rerun. It reuses the bucket and role and reapplies their
configuration. It stops if the bucket is inaccessible or in a different region.
If the globally unique bucket name is already taken, choose another name and
update the script, JSON policies, and your user's bootstrap policy consistently.

The bucket has versioning, SSE-S3 encryption, blocked public access, disabled
ACLs, and a policy requiring HTTPS. The role trusts only `BootstrapUser` and
has separate inline policies for state access and L1 infrastructure management.
State access is limited to `dev/terraform.tfstate` and its `.tflock` object.

`scripts/policies/terraform-infra.json` covers VPC/subnets/routes/NAT/security
groups, EC2 launch templates and instances, the backend ASG, ALB, PostgreSQL RDS
and snapshots, RDS-managed secrets, instance roles/profiles, ECR image publishing,
SSM shell access, and application artifact/access-log buckets. Delete actions are
included for environment teardown. It does not grant access to delete the state bucket.

Use descriptive names ending in `-dev`, such as `vpc-dev`, `app-dev`, `alb-dev`,
`postgres-dev`, `db-subnets-dev`, `app-instance-dev`, and `app-image-dev`. For
subnets include the AZ before the environment suffix, such as `app-a-dev`.
Final snapshot identifiers also end in `-dev`. S3 bucket names add the account ID
for uniqueness: `terraform-state-dev-432649419320`, `artifacts-dev-432649419320`,
and `access-logs-dev-432649419320`. The infrastructure policy allows management
of only the last two storage buckets; state access is granted separately.
IAM roles and profiles use the default `/` path. Resource ARNs
are scoped to account `432649419320` where supported; regions remain unrestricted
so bootstrap can use your chosen region. EC2 write access covers the listed
operations throughout this account because networking resource IDs are generated.
Read/discovery operations and ECR authentication use `Resource: "*"` where needed.
This is an initial L1 permission set; keep it aligned with the actual Terraform
resources as those are added. Optional ACM/DNS, custom KMS keys, CloudWatch log
exports, CI/CD, and GitLab runners are outside this policy.

The role has no direct IAM permission to modify `terraform-deploy-dev` or
`BootstrapUser`. It can manage
inline policies on `*-dev` instance roles; those policies must be reviewed,
as a role-name restriction does not constrain the permissions inside an inline
policy. `iam:PassRole` is limited to these instance roles and EC2. Managed policy
attachments are limited to SSM core access and ECR read-only access. Prefer a
repository-scoped inline ECR pull policy for the app role when defining Terraform.
An explicit deny protects `terraform-deploy-dev`, which also matches `*-dev`,
from modification by the deployment role itself. AWS-generated names for AMIs,
RDS-managed secrets, service-linked roles, and session IDs stay unchanged.
RDS master secret values are not readable through the deployment policy; grant
runtime secret access explicitly to the app's instance role.

The script prints the role profiles to add to `~/.aws/config`. If those profiles
are not ready, it stops after creating the AWS resources; add the profiles and
rerun the same command. The intermediate `credential_process` profile lets
Terraform obtain temporary credentials from the browser-based AWS CLI login.
The script verifies that `terraform-dev` assumes `terraform-deploy-dev`, then runs
`terraform init` in `infra/envs/dev` with the S3 backend and native state locking.
It does not edit your AWS config or run `plan` or `apply`.

Once bootstrap and initialization succeed, detach `PetProjectBootstrap` from
the user. Keep the login and assume-role policies. Reattach bootstrap permissions
only if you need to rerun setup or change the role's policies.

## Later Terraform use and cleanup

Use Terraform 1.10 or newer with the S3 backend, bucket `terraform-state-dev-432649419320`, key
`dev/terraform.tfstate`, the chosen region, and `use_lockfile = true`.
Select `AWS_PROFILE=terraform-dev` for both the backend and AWS provider.
Bootstrap handles initialization. Planning and applying remain manual steps.
Initialization alone does not provision application infrastructure or necessarily
create a state object; resource state is persisted when Terraform has state to save.

## Network step

`infra/modules/network` creates `vpc-dev` (`10.0.0.0/16`) across two AZs:

| Tier | AZ A | AZ B | Default route |
| --- | --- | --- | --- |
| Web | `10.0.0.0/24` | `10.0.1.0/24` | Internet gateway |
| App | `10.0.2.0/24` | `10.0.3.0/24` | NAT in web A |
| DB | `10.0.4.0/24` | `10.0.5.0/24` | None; isolated |

Web subnets are public through their route table; automatic public instance IPs
are disabled on all subnets. A single NAT serves both app subnets, so NAT egress
depends on AZ A and traffic from AZ B can incur cross-AZ charges.

The S3 gateway endpoint adds a service-prefix route to the app route table.
Four interface endpoints (`ecr.api`, `ecr.dkr`, `ssm`, `ssmmessages`) each create
an interface in both app subnets, with private DNS enabled. Their security group
accepts HTTPS only from `app-dev`, the SG intended for the later backend ASG.
That app SG currently has outbound access and no inbound rules; ALB access will
be added with the application step. Current SSM agents use `ssmmessages`; the
legacy `ec2messages` endpoint is not created. Endpoints use the default service
endpoint policies; instance IAM policies must still authorize API calls.

The default infrastructure region is `us-east-1`, matching the current bootstrap
setup. Change `aws_region` if your chosen region differs. Optional
`availability_zones` selects an explicit pair; otherwise the first two available
standard AZ names are selected. Keep the selected pair stable after creation.

After adding the AWS provider and module, initialize again, then review the plan:

```bash
export AWS_PROFILE=terraform-dev
terraform -chdir=infra/envs/dev init
terraform -chdir=infra/envs/dev plan -out=network.tfplan
terraform -chdir=infra/envs/dev apply network.tfplan
terraform -chdir=infra/envs/dev output network
```

Interface endpoints have hourly and data-processing charges, in addition to the
NAT gateway. To remove all four interface endpoints and their SG later, keep this
setting in a local `.tfvars` file so subsequent plans do not recreate them:

```hcl
enable_interface_endpoints = false
```

For example, save it as `infra/envs/dev/terraform.tfvars`, then run the normal
plan/apply commands. The S3 gateway endpoint and NAT stay in place. No EC2, ALB,
or RDS instances are created by this network step.

Bootstrap resources are separate from the environment's Terraform lifecycle.
Destroy the environment before removing the role or bucket. When retiring the lab,
remove all state-object versions and delete markers before deleting the bucket.
Retain the backend while the environment is still managed; don't delete state first.

## Switching from the previous names

S3 buckets cannot be renamed. Create the new state bucket through bootstrap or
the console and update the IAM policy ARNs first. If the old backend already
contains managed resource state, retain it and migrate using `terraform init
-migrate-state` with the new backend settings; the script deliberately does not
perform automatic state migration. If it was only initialized and has no resource
state, reinitialize with `-reconfigure` and the new settings. Update your role
profile to the new ARN. Remove old resources only after checking the new setup.
