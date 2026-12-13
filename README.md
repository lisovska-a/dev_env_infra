> **Deployment configuration:** load the `dev` settings as described in [docs/github-dev-configuration.md](docs/github-dev-configuration.md) before using these commands. IAM JSON sources are templates: render them into `.build/policies/` before pasting or applying. No account-specific `.tfvars` is committed.

# dev_env_infra

Bootstrap and remote Terraform backend for the dev environment.

## Bootstrap


commands for firtst start after bootstrap

The script creates the `${TF_STATE_BUCKET}` S3 bucket and `terraform-deploy-dev` in
account `${AWS_ACCOUNT_ID}`.

Before running:

- Authenticate as `BootstrapUser` using `aws login --profile bootstrap`.
- Install Terraform 1.10 or newer.
- Attach `SignInLocalDevelopmentAccess`, `PetProjectBootstrap`, and
  `PetProjectAssumeTerraformRole` to that user, as discussed during account setup.
- Set the bucket ARN in `PetProjectBootstrap` to `arn:aws:s3:::${TF_STATE_BUCKET}`.
- Update the role ARN in both your bootstrap and assume-role policies to
  `arn:aws:iam::${AWS_ACCOUNT_ID}:role/terraform-deploy-dev`. Your existing policy names
  can remain unchanged; descriptive replacements would be `bootstrap-dev` and
  `assume-terraform-dev` if you recreate those policies. Keep using the existing
  `BootstrapUser` and its `bootstrap` login profile.
- Choose an AWS region. The example below uses `eu-central-1`; use your intended
  region consistently. Alternatively, omit `AWS_REGION` to use the profile's region.

```bash
AWS_PROFILE=bootstrap bash scripts/bootstrap.sh
```

The script can be rerun. It reuses the bucket and role and reapplies their
configuration. It stops if the bucket is inaccessible or in a different region.
If the globally unique bucket name is already taken, choose another name and
update the dev variables, re-render the JSON policies, and update your user's bootstrap policy consistently.

The bucket has versioning, SSE-S3 encryption, blocked public access, disabled
ACLs, and a policy requiring HTTPS. The role trusts only `BootstrapUser` and
has separate inline policies for state access and L1 infrastructure management.
State access is limited to `${TF_STATE_KEY}` and its `.tflock` object.

`scripts/policies/terraform-infra.json` covers VPC/subnets/routes/NAT/security
groups, EC2 launch templates and instances, the backend ASG, ALB, PostgreSQL RDS
and snapshots, RDS-managed secrets, instance roles/profiles, ECR image publishing,
SSM shell access, and application artifact/access-log buckets. Delete actions are
included for environment teardown. It does not grant access to delete the state bucket.

Use descriptive names ending in `-dev`, such as `vpc-dev`, `app-dev`, `alb-dev`,
`postgres-dev`, `db-subnets-dev`, `app-instance-dev`, and `app-image-dev`. For
subnets include the AZ before the environment suffix, such as `app-a-dev`.
Final snapshot identifiers also end in `-dev`. S3 bucket names add the account ID
for uniqueness: `${TF_STATE_BUCKET}`, `${ARTIFACTS_BUCKET_NAME}`,
and `${ACCESS_LOGS_BUCKET_NAME}`. The infrastructure policy allows management
of only the last two storage buckets; state access is granted separately.
IAM roles and profiles use the default `/` path. Resource ARNs
are scoped to account `${AWS_ACCOUNT_ID}` where supported; regions remain unrestricted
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

Use Terraform 1.10 or newer with the S3 backend, bucket `${TF_STATE_BUCKET}`, key
`${TF_STATE_KEY}`, the chosen region, and `use_lockfile = true`.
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

## Flask app and ECR

`app/` contains **Daylight**, a responsive shared planner. Day/week/month views
filter tasks by their planned dates. Create, edit, complete and delete tasks;
choose categories/priorities; search tasks and notes; navigate the calendar; and
save colourful notes. The initial workspace contains ten sample tasks and three
notes, inserted once. Removing sample data does not make it reappear.

In AWS, SQLAlchemy/psycopg connects to private RDS PostgreSQL. The container reads
the RDS-managed secret through boto3 using the EC2 instance profile, caches it in
memory, and verifies the RDS certificate/hostname. Production refuses to fall back
to SQLite. `/etc/app-dev/runtime.env` contains connection metadata and the secret
ARN only, never the password. IMDSv2 remains required; the app's hop limit is two
so the SDK can obtain credentials through Docker's bridge. This is a shared dev
workspace with no user accounts or private per-user data.

`/health` reports process liveness independently of RDS. `/ready` checks the DB and
required task/note columns. After migrations, CI seeds the demo once and checks
`/ready` before marking a release known-good. Migration `002_daylight_workspace.sql`
adds task/settings tables and note fields without replacing existing notes.

Gunicorn listens on port 8000. The image remains multi-stage, Python 3.12 / Alpine,
non-root, and compatible with the read-only filesystem and `/tmp` tmpfs. Assets
are served locally; there are no frontend package/CDN dependencies.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r app/requirements.txt
.venv/bin/python -m unittest discover -s app -p 'test_*.py'
APP_ENV=local .venv/bin/python app/app.py
# Open http://127.0.0.1:5000. Local mode uses app/instance/daylight.sqlite3.
```

To try the container locally, start Docker Desktop and run:

```bash
docker build -t app-dev app
docker run --rm -p 8000:8000 --read-only --tmpfs /tmp:rw,nosuid,size=64m \
  -e APP_ENV=local -e DATA_DIR=/tmp/daylight app-dev
# Open http://localhost:8000 in your browser.
```

Local-container demo data is disposable and disappears when that container is
removed. RDS data persists across application/container/ASG replacement while the
database exists. Set `SEED_DEMO_DATA=false` in the runtime environment template
before deploying if you want a fresh empty AWS workspace.

The hosted app-test job starts disposable PostgreSQL 17 and runs the real additive
migrations plus API persistence checks. For a local disposable test DB whose name
ends in `_test`, set `TEST_DATABASE_URL=postgresql+psycopg://.../daylight_test` before
running the tests. Without it, PostgreSQL integration tests are explicitly skipped.
Apply the updated Terraform configuration/documents first, then run app delivery;
new runtime metadata, the IMDS hop limit, schema migration and initial demo seeding
are required before the AWS workspace is usable.

The private `app-image-dev` repository is owned by the separate Terraform root
`infra/bootstrap/ecr`, with AES256 encryption, immutable version/commit tags,
mutable `latest`, and scanning on push. Workload Terraform only looks it up.

Before the first workload deployment, run **Pre-setup dev infrastructure** from main:

```bash
gh workflow run ecr-bootstrap.yml --ref main
```

It uses hosted runners to create ECR and publish a tested/scanned initial image
only when `latest` is missing, using the dedicated ECR role/state. A second job
uses the existing CI apply role to create the private worker, network and storage
in the workload state. A job on that worker verifies registration and Docker.
Then run **Terraform dev** for the remaining infrastructure and **App dev** for
deployment/migrations, waiting for each workflow to succeed before the next.
See [pre-setup and cleanup](docs/ecr-bootstrap/README.md) for prerequisites,
state ownership and the hosted-runner bootstrap exception.

For local recovery, `bash scripts/publish-image.sh` now discovers ECR through the
AWS API, so it does not need workload Terraform outputs or an initialized backend.
It builds/pushes `linux/amd64` for `t3.micro`, including from Apple Silicon.
Docker Desktop and Buildx must be available. It uses your selected AWS profile;
no AWS keys are embedded. This local recovery command updates `latest` explicitly.
The default tag combines the Git commit and UTC build time. An optional argument
sets a unique tag explicitly, for example `bash scripts/publish-image.sh v1.0`.
Commit application changes before publishing if you want the commit in the tag
to identify the exact source. Each publication also updates `latest`; unique build
tags remain immutable and cannot be reused for another push.
Scanning on push does not itself reject vulnerable images; CI scan gates come later.

Results are saved under the ignored `.build/` directory:

- `publish-<tag>.log`: build/push output and the final image reference.
- `image-uri.txt`: the most recently successfully published image reference.
- `image-uri-<tag>.txt`: a copy for this publication.

The image reference is a Docker URI, not a browser link:
`${AWS_ACCOUNT_ID}.dkr.ecr.us-east-1.amazonaws.com/app-image-dev:latest`.
The digest is printed in the log for reference; no image URI needs copying into Terraform.
If publishing fails, consult that run's log; an older `image-uri.txt` may remain.

## Backend ASG, ALB, and SSM

`infra/modules/cloudfront` provides the public HTTPS URL using AWS's
`*.cloudfront.net` certificate, without buying a domain. HTTP redirects to HTTPS;
API caching is disabled. The ALB in both web subnets accepts port 80 only from
CloudFront and forwards requests only with the generated origin verification
header. Its target group uses port 8000 and `/health` checks. App ingress allows
only the ALB SG; port 22 stays closed. TLS terminates at CloudFront; the origin
hop remains HTTP. See [HTTPS setup, permissions and rollout](docs/https.md).

After the infrastructure workflow succeeds, open its published application URL or
run `terraform -chdir=infra/envs/dev output -raw app_url`. App deployment,
migration readiness and rollback discover the same HTTPS URL through the AWS API;
they do not use the restricted ALB hostname as a public entry point.

`infra/modules/ec2` creates the EC2-trusted `app-instance-dev` role and instance
profile, an `app-dev` launch template, and an ASG with min/desired/max all set to
one. The ASG launches the actual EC2 instance in one of the two private app
subnets; it does not create an instance per subnet. It attaches instances to the
ALB target group automatically. Instances have no key pair or public IP, require
IMDSv2, and use an encrypted 12 GiB gp3 root volume removed on termination.
The role has SSM core permissions and pull-only access to the app ECR repository.

The default AMI lookup selects the latest official Ubuntu 24.04 LTS amd64 image owned
by `099720109477`. Set `ami_id` in `TF_SETTINGS_JSON` to the selected output ID if
you want to keep subsequent AMI releases from changing your launch template.
`ECR_REPOSITORY_NAME` is configured in the dev environment. Terraform passes the
repository URL to the SSM bootstrap document, which resolves `:latest` on first boot. New launch-template
versions trigger an instance refresh. With capacity one and refresh minimum health zero,
updates can interrupt service. Terraform waits up to 20 minutes for one healthy
ALB target during creation; the initial boot has a 15-minute health grace period.

After publishing, deploy using a full plan:

```bash
export AWS_PROFILE=terraform-dev
terraform -chdir=infra/envs/dev init
terraform -chdir=infra/envs/dev plan -out=backend.tfplan
terraform -chdir=infra/envs/dev apply backend.tfplan
terraform -chdir=infra/envs/dev output -raw app_url
curl --fail "$(terraform -chdir=infra/envs/dev output -raw health_url)"
```

Publishing a new `latest` image does not change Terraform configuration or restart
existing containers. Ordinary host reboots restart the existing container without
pulling a new image. To deploy a newly published image to an existing ASG, request
an instance refresh after the push:

```bash
aws autoscaling start-instance-refresh --auto-scaling-group-name app-dev \
  --profile terraform-dev --region us-east-1 \
  --preferences '{"MinHealthyPercentage":0,"MaxHealthyPercentage":100,"InstanceWarmup":180}'
```

With one instance this interrupts service during replacement. `latest` is a tag,
not an automatic search for the most recently pushed image: our publish script
updates that tag explicitly. The ECR-only apply and image publication must happen
before the first full apply; changing the tag does not remove this boot prerequisite.

Open the `app_url` in a browser. If creation times out, inspect the target group's
health status and the instance's cloud-init logs before retrying. SSM CLI access
requires the local Session Manager plugin and a valid `terraform-dev` profile:

```bash
aws ec2 describe-instances --region us-east-1 --profile terraform-dev \
  --filters 'Name=tag:aws:autoscaling:groupName,Values=app-dev' \
  'Name=instance-state-name,Values=running' \
  --query 'Reservations[].Instances[].InstanceId' --output text
aws ssm start-session --target i-INSTANCE_ID --region us-east-1 --profile terraform-dev
```

`infra/templates/app-user-data.sh.tftpl` targets Ubuntu 24.04 LTS x86-64 with
cloud-init and systemd. Canonical's AWS images normally include SSM Agent as a
Snap. The script starts that existing agent, supports an existing systemd/DEB
installation, or installs the Snap if neither exists. It avoids running two
agent installations. The launch template receives the rendered script:

```hcl
user_data = templatefile("${path.module}/../../templates/app-user-data.sh.tftpl", {
  aws_region = var.aws_region
})
```

The EC2 module base64-encodes this script for the launch template. It runs as root
on the instance's first boot:

1. Install curl and CA certificates using APT.
2. Enable/start the existing SSM Agent, or install its regional Debian package
   if neither the Snap nor systemd package is present.

Terraform publishes three command documents in `infra/envs/dev/ssm.tf`:

- **Bootstrap:** `SSM_BOOTSTRAP_DOCUMENT`, applied automatically through a State
  Manager association matching the backend Name/Environment/Project tags. It
  installs Docker, AWS CLI, migration dependencies and CA certificates, writes
  non-secret RDS connection metadata, and starts the initial container by digest.
  Re-runs preserve an existing release. The association is created before the
  ASG; ALB target health verifies the instance finished app setup.
- **Deploy:** `SSM_DEPLOY_DOCUMENT`, called by app delivery/rollback with an
  immutable image URI. It replaces the container and restores the previous one
  on a startup/health failure.
- **Migrate:** `SSM_MIGRATE_DOCUMENT`, called by the main-only migration job after
  deployment. The backend reads its RDS-managed secret, applies numbered SQL
  migrations with a checksum ledger, and seeds the demo workspace once.

Docker restarts the existing container after a reboot. On ASG replacement,
cloud-init starts SSM and the association configures the new backend. Runner
cloud-init still installs/registers GitHub separately; it must work during the
earlier pre-setup step, before application documents/RDS exist.

The instance has an EC2-trusted role and instance profile with
`AmazonSSMManagedInstanceCore`, ECR authorization-token permission, and pull
permissions scoped to the repository ARN. IMDSv2 is required. APT package
downloads and the AWS CLI installer need NAT. SSM uses interface endpoints when
enabled, otherwise NAT. SSM requires no inbound SG rule; app traffic is allowed only from
the ALB SG. No database or GitLab runner resources are included yet.

After launch, inspect `/var/log/cloud-init-output.log`,
`snap services amazon-ssm-agent`, and `docker logs app-dev` via SSM. If the agent
installation itself fails, SSM is unavailable; inspect EC2 boot output where
available and fix the user data before replacing the instance.

AWS references: [Ubuntu SSM installation](https://docs.aws.amazon.com/systems-manager/latest/userguide/agent-install-ubuntu.html)
and [ECR image publishing](https://docs.aws.amazon.com/AmazonECR/latest/userguide/docker-push-ecr-image.html).

The `module.asg` address was renamed to `module.ec2` with a Terraform `moved`
block so existing module resources retain their state addresses through the
rename. Run `terraform init` after pulling this change. Switching the AMI still
creates a new launch-template version and refreshes the instance.

## PostgreSQL, standby, and managed password

`infra/modules/db` declares `postgres-dev`, a PostgreSQL 17 RDS DB instance with
`db.t3.micro`, 20 GiB of encrypted gp3 storage, and seven days of automated backup
retention. These settings are in the dev `TF_SETTINGS_JSON` variable. `db_multi_az = true`
provisions a synchronous standby in another AZ; this is one Multi-AZ DB instance
deployment, not two separately managed Terraform DB resources. The standby is
for failover and does not provide a separate read endpoint. Multi-AZ provisions
and bills primary and standby resources; it is not a single-instance-cost setup.

The DB subnet group contains only `db-a` and `db-b`, whose route table has no
internet default route. `publicly_accessible = false`; the DB SG accepts TCP
5432 only from `app-dev`, not from a VPC CIDR or the internet. The existing app
egress rule allows that connection. The Flask application is still the same
database-free greeting; this step does not add schema creation or app DB calls.

`manage_master_user_password = true` tells RDS to generate and rotate the master
password in **AWS Secrets Manager**. Systems Manager Session Manager provides
shell access; Systems Manager Parameter Store is a different secret/configuration
store. RDS's managed-password integration uses Secrets Manager. There is no
separate password resource or Parameter Store copy to keep synchronized.

Terraform reads only the secret ARN, not its value. The deployment and instance
roles are not given `GetSecretValue` access by this step. When connecting the app,
create a restricted database user instead of using the master account for normal
requests, and grant runtime access to its own credential. The master password is
not inserted into user data, container configuration, tfvars, or Terraform outputs.

The `database` output includes host, port, database name, DB SG ID, and the
RDS-managed secret ARN. Review the new database in a normal plan before applying:

```bash
export AWS_PROFILE=terraform-dev
terraform -chdir=infra/envs/dev init
terraform -chdir=infra/envs/dev plan -out=database.tfplan
terraform -chdir=infra/envs/dev apply database.tfplan
terraform -chdir=infra/envs/dev output database
```

Automated backups use RDS-managed storage. They cannot be redirected to our own
S3 bucket. This environment uses native RDS backups only, with no additional S3
bucket or export jobs. Native snapshots can restore an RDS instance; snapshot
exports to a customer bucket would instead contain Parquet data for analysis.

For dev teardown, `db_skip_final_snapshot = true` and automated backups are deleted
with the DB. While the DB exists, seven-day backups remain enabled. To preserve a
final native snapshot instead, set `db_skip_final_snapshot = false` and supply a
unique `db_final_snapshot_identifier` ending in `-dev`. Retained snapshots need
explicit cleanup afterward and continue to incur storage charges. Deleting the
DB also deletes its RDS-managed secret. Retaining native snapshots does not save
the password into Terraform state.

AWS references: [Multi-AZ standby](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZSingleStandby.html),
[RDS-managed passwords](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/rds-secrets-manager.html),
and [snapshot exports](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_ExportSnapshot.html).

## Switching from the previous names

S3 buckets cannot be renamed. Create the new state bucket through bootstrap or
the console and update the IAM policy ARNs first. If the old backend already
contains managed resource state, retain it and migrate using `terraform init
-migrate-state` with the new backend settings; the script deliberately does not
perform automatic state migration. If it was only initialized and has no resource
state, reinitialize with `-reconfigure` and the new settings. Update your role
profile to the new ARN. Remove old resources only after checking the new setup.

## GitHub Actions worker and artifact storage

`infra/modules/github_runner` is separate from the application module: it has no
ALB target group, no inbound ports, and its own IAM role and security group.
It launches one Ubuntu 24.04 x86_64 `t3.micro` through an ASG (min/desired/max 1),
with an encrypted 30 GiB disk, IMDSv2, Docker, AWS CLI and SSM Agent. User data
installs the latest official Actions runner, verifies the archive SHA-256 against
GitHub release metadata, registers it, and starts its systemd service as `runner`.
No custom AMI build is needed. Check `/var/log/cloud-init-output.log` through SSM
if installation fails. ASG EC2 health does **not** check GitHub registration;
Terraform apply succeeding does not prove the runner is online.

The existing private `app-image-dev` ECR repository is reused. The new storage
module creates `${ARTIFACTS_BUCKET_NAME}` and `${ACCESS_LOGS_BUCKET_NAME}`,
with public access blocked, TLS required, SSE-S3 encryption, and artifact
versioning. S3 server access logs from the artifact bucket go to the separate log
bucket; this does not enable ALB access logging. Log delivery is best effort.
The worker can read/write/delete artifacts and pull/push ECR images; it cannot
access Terraform state, DB credentials, or the log bucket through its role.

Before enabling the worker:

1. In GitHub settings, create an expiring **fine-grained personal access token**
   restricted to `${REPOSITORY}`, with repository **Administration:
   Read and write**. Your GitHub identity must administer this repository.
2. In AWS Systems Manager → Parameter Store (region `us-east-1`), use an
   authorized administrator to create `/dev/github/runner-token` as
   **SecureString**, using the default `aws/ssm` key. Store the GitHub token as its
   value. Do not paste it into Terraform, user data, terminal commands, or Git.
   Terraform intentionally does not create/read this secret parameter.
3. Set `enable_github_runner` to `true` in dev `TF_SETTINGS_JSON`. Review
   `github_repository` and `github_token_parameter_name` there.
4. Run normal init/plan/apply with `AWS_PROFILE=terraform-dev` and check GitHub →
   repository Settings → Actions → Runners for `github-runner-dev` to be **Idle**.

At each launch, the instance fetches that SecureString with its temporary AWS
instance-role credentials, then requests a fresh GitHub runner registration token.
Registration tokens expire after one hour; the stored PAT lets replacements mint
new ones. The registration token is passed through the configuration process's
environment, not embedded in user data or a command argument. The runner then
uses its own GitHub-generated credentials. A fixed runner name and `--replace`
replace the previous registration when the ASG replaces its single instance.
A GitHub App would be a suitable later improvement to replace the PAT.

When rebuilding the ASG, rotate the stored PAT first (create replacement in
GitHub, overwrite the SecureString, revoke the old PAT). Terraform does not rotate
GitHub credentials. An expired/revoked PAT prevents new instances registering;
updating the parameter does not automatically rerun cloud-init. Replace a failed
instance after fixing it. Destroy leaves an offline GitHub registration and the
manually-created parameter; remove these manually when finished.

Use `runs-on: [self-hosted, Linux, X64, dev]` in a trusted workflow. Host shell
steps can build Docker images, authenticate using `aws ecr get-login-password`,
and upload artifacts with `aws s3 cp`; no AWS access keys or OIDC role assumption
are needed on this host. Use unique ECR build tags and update the mutable `latest`
tag to select the image for new application instances. Container jobs do not automatically inherit host IMDS credentials
(the hop limit is 1). `t3.micro` is suitable only for small builds.

Only run trusted code: Docker-group membership gives host-level access, and jobs
can use the worker's AWS permissions and read its registration PAT from SSM.
Do not route untrusted fork PRs to this persistent privileged worker. There is no
workflow added automatically in this step.

Both new buckets use `force_destroy = true`: `terraform destroy` permanently
removes artifacts, versions, and logs. Objects have no automatic expiration;
clean up old artifacts/logs to control storage use. Set `enable_github_runner =
false` to remove only the worker while keeping storage and the application.

References: [GitHub runner registration API](https://docs.github.com/en/rest/actions/self-hosted-runners),
[S3 server access logging](https://docs.aws.amazon.com/AmazonS3/latest/userguide/enable-server-access-logging.html).

## Terraform GitHub Actions workflow

`.github/workflows/terraform.yml` validates Terraform, creates read-only PR plans,
and applies `main` on the private runner after approval through the protected
`dev` environment. AWS authentication uses OIDC, with separate plan/apply roles.
Before enabling it, follow the manual IAM and environment setup in the
[complete workflow walkthrough](docs/terraform-workflow.md). That guide explains
each job, command, permission, artifact, and the remaining application-CI work.
The workflow tests the app, audits Python dependencies, builds an image on the
private worker, and scans that exact image before Terraform can plan/apply. After the approved main Terraform apply, it promotes that exact scanned archive
to ECR without rebuilding: commit SHA, auto-incremented `v1.N`, and mutable `latest`.
Bootstrap still requires publishing `latest` manually before the first application
deployment. Local commands above remain for bootstrap and recovery.

The OIDC provider and both CI IAM roles are created manually in AWS IAM, outside
Terraform. Follow [manual IAM setup](docs/manual-oidc/README.md); the exact trust
and permission JSON files are provided there. The workload workflow uses the
same role ARNs and manages only `infra/envs/dev`.

The `t3.micro` GitHub worker enables a persistent 2 GiB swap file on its encrypted
root disk. Terraform CI uses `-parallelism=2` to reduce peak memory pressure.
Swap helps small jobs finish but is slower than RAM; it is not capacity for large
Docker builds. Runner launch-template updates do not automatically refresh its
ASG, because that could terminate the worker executing Terraform. After jobs finish,
refresh `github-runner-dev` from your local terminal when runner replacement is
needed. The app ASG continues to use automatic instance refresh.

Promotion is implemented by `scripts/promote-image.py`: it verifies the archive
checksum, full commit, image config ID, architecture and commit label, then pushes
one image and adds the version/latest tags using ECR manifest operations. Retrying
the same artifact reuses its version. A commit tag pointing at a different build
fails rather than being overwritten. Published digest/version metadata is retained
as a 30-day workflow artifact. The following SSM step replaces the running
container with this digest and checks its image ID and local health, followed by
the public ALB health check. Failed container startup restores the old container. Swapping to Alpine changes the container userspace only; EC2
hosts remain Ubuntu. Future native Python dependencies must support musl or be
built in the dependency stage.

The approved main workflow now deploys the promoted image by digest through SSM.
Attach `docs/manual-oidc/app-deploy-permissions.json` to `terraform-ci-apply-dev`
as the inline policy `app-deploy-dev` before running it. It permits our custom
`app-deploy-dev` and `app-migrate-dev` documents on app-tagged instances rather
than arbitrary `AWS-RunShellScript` commands. Terraform publishes these documents
from `infra/envs/dev/ssm.tf`; app delivery invokes their approved default versions,
pinned to numeric versions per execution. The document embeds the deployment
script, so the runner passes only the image digest. Migration passes SQL data to
the separate document; DB connection metadata is fixed by Terraform and its
password is fetched on the backend.

The one-time IAM setup also requires the scoped **customer-managed**
`ssm-document-management-dev` policy on the CI and human Terraform roles. Publish
the Terraform documents before enabling the updated app callers. See
[SSM document ownership and first rollout](docs/terraform-workflow.md#deploy-the-promoted-image-through-ssm)
for the exact policy commands and rollout order. These changes have been checked
locally; the documents and updated IAM policies have not yet been applied to AWS.

### Separate app and infrastructure pipelines

`.github/workflows/terraform.yml` runs only for infrastructure changes (or a
manual dispatch): validate → plan → approved apply. `.github/workflows/app.yml`
runs for app/deployment-script changes: test → audit → build → scan → approved
ECR promotion → SSM deployment → ALB health check. The app workflow discovers
ECR and ALB through AWS APIs and never initializes Terraform or reads its state.
Infrastructure, the runner, and the initial app image must already exist.
Both deployment jobs share a concurrency group so they do not mutate dev at the
same time. The app job currently reuses the existing OIDC deployment role; its
permissions have not been reduced to an app-only role yet.

### Database migrations

The app workflow now finishes with a main-only **Migrate database schema** job on
our private runner. The runner sends an SSM command to the deployed backend;
only that backend's security group can reach PostgreSQL. Apply the infrastructure
change first: `app-instance-dev` needs the new `app-database-secret-dev` policy.
It grants `GetSecretValue` only for this RDS instance's managed secret. Neither
the runner nor CI needs permission to read the secret value.

```bash
export AWS_PROFILE=terraform-dev
terraform -chdir=infra/envs/dev plan -out=migrations.tfplan
terraform -chdir=infra/envs/dev apply migrations.tfplan
```

Review the plan before applying, or use the separate Terraform workflow. On a
commit changing both infrastructure and app delivery, finish the infrastructure
run first; the two workflows do not guarantee execution order.

Add new numbered SQL files to `app/migrations/`. `001_create_notes.sql` creates a
small `notes` table. The migration command creates `appdb` if absent and maintains
`schema_migrations` with a SHA-256 checksum per file. It serializes schema changes
with a PostgreSQL advisory lock, commits DDL and ledger entries together, skips
already-applied files, and rejects edits to applied files. Never edit or delete an
applied migration: add a new file. Use additive, backward-compatible SQL so older
application versions keep working after rollback. Daylight reads/writes the tasks
and notes created by these additive migrations. The migration document then runs
the container's `flask seed-demo` command, which records a one-time marker and
does not overwrite or restore existing user data.

We chose a small Python/SQL migration runner rather than a Terraform PostgreSQL
provider: schema deployment stays in app delivery, Terraform does not need DB
network access or passwords, and failures roll back transactionally. The host
uses Ubuntu's `python3-psycopg2` package. It reads Secrets Manager into memory and
connects with certificate/hostname verification using AWS's RDS CA bundle. No
password is written to artifacts, user-data, command arguments, or Terraform.
The RDS master account is used for this small exercise; a dedicated migration
user is a future least-privilege improvement.

To demonstrate repeatability, run the full app workflow twice. The second migration invocation
prints `Already applied`. A failed migration fails the pipeline and does not mark
the release as known-good. A migration failure does not automatically revert the
already-deployed app container.

### Manual release rollback

After successful migration and a fresh health check, the pipeline adds an
immutable ECR marker such as `deployed-v1.2` to that release's digest. Only marked
releases can be selected for rollback. Versions published before this mechanism
was installed are not automatically marked as known-good.

```bash
# List successful release markers.
aws ecr list-images --profile terraform-dev --region us-east-1 \
  --repository-name app-image-dev \
  --query 'imageIds[?starts_with(imageTag || `""`, `"deployed-v"`)].imageTag' \
  --output table

# Replace v1.2 with the previous successful version you want to restore.
gh workflow run rollback.yml --ref main -f version=v1.2
```

The **Rollback app dev** workflow runs only from main on the private worker.
It resolves the known-good version to its digest, redeploys through SSM, checks
local and ALB health, and only then restores ECR `latest`. New ASG instances will
therefore pull that restored version. No image is rebuilt, no new version number
is allocated, and no Terraform commands run. The workflow shares release
concurrency with app delivery and deployment concurrency with infrastructure.
Keep the required ECR versions; deleting them removes the ability to roll back.
Database migrations are not reversed by application rollback. Destructive schema
changes require a separate recovery plan.

For the defence: create two successful releases, dispatch rollback to the first,
show the workflow success and SSM image digest, then verify `latest` points to the
first release and `/health` succeeds. This manual demonstration has not yet been
performed against AWS for these changes.

### Mentor review: implemented versus demonstrated

The last verified infrastructure run is
[47145552642](https://github.com/${REPOSITORY}/actions/runs/47145552642)
and the last verified app deployment is
[47157162899](https://github.com/${REPOSITORY}/actions/runs/47157162899).
That app run published and deployed `v1.1` with passing dependency/image scans,
SSM container replacement and an ALB health check. These runs precede the new
migration and manual rollback jobs; they are not evidence that those jobs ran.

Show the mentor:

1. The network and security boundaries: six subnets, private app/runner/DB,
   ALB-to-app and app-to-DB security-group rules, NAT and optional endpoints.
2. Terraform modules, S3 state/native locking, instance profiles/IMDSv2, RDS
   encryption, retention and Multi-AZ; explain the separate bootstrap resources.
3. The two green runs above, short-SHA/version tags in ECR, scan reports,
   deployment metadata, app URL and an SSM session without SSH.
4. The separate Terraform and app workflows: immutable artifact promotion,
   private-worker builds/deployments, OIDC roles and serialized mutation jobs.
5. New migration code and local PostgreSQL proof: creation, second-run skip,
   checksum rejection and transactional rollback. Explain that AWS migration
   execution still requires applying the backend secret-read IAM change.
6. The manual rollback workflow and tests. Live rollback proof still requires
   two successful releases with `deployed-v1.N` markers and a rollback run.

Disclose the remaining gaps: protection rules were deliberately deferred; the
`dev` environment currently has no enforced reviewer gate; explicit-main OIDC
hardening is prepared but not applied; feature pushes without a PR are not yet
covered; GitHub Actions replaces the requested GitLab platform (mentor acceptance
needed); HTTPS, provider caching, unchanged-plan proof and a final complete
teardown/cleanup demonstration remain. The repository is private, so arrange
mentor access. Do not claim full L2 completion until outstanding requirements
are demonstrated or explicitly accepted as deviations.

The next safe live sequence is: apply the backend IAM change through the Terraform
workflow; run app delivery and verify its migration job; run it again to prove
idempotency; create a second successful release; dispatch rollback to the first;
verify the container digest, ECR `latest`, and public health. Finally perform an
unchanged plan and the documented teardown from a machine other than the worker.

### ECR now has a separate lifecycle

The initial repository/image can be recreated independently through
`.github/workflows/ecr-bootstrap.yml`, before the private worker exists.
Workload destroy preserves ECR. To delete its images too, destroy
`infra/bootstrap/ecr` separately **after** destroying the workloads. The dedicated
role and state bucket are retained bootstrap resources. See the bootstrap guide
for exact commands. This supersedes earlier teardown evidence that counted ECR
inside the 69-resource workload state.

### Manual hosted-runner teardown

Run **Destroy dev infrastructure** from main after the workflow is committed:

```bash
# Preview only (default): show both destroy plans; skip both applies.
gh workflow run destroy.yml --ref main

# Plan, then apply both destroy plans.
gh workflow run destroy.yml --ref main -f apply_destroy=true
```

In GitHub Actions, open **Destroy dev infrastructure → Run workflow** and use
the **Apply destroy plans** checkbox. It defaults to unchecked. Checking it
authorizes both applies at the start of that run; there is no later approval
prompt. To review first, run once unchecked and start a new checked run afterward.

It runs on GitHub-hosted Ubuntu, so it can delete the private EC2 runner without
interrupting itself. Four jobs run in order: workload plan, ECR plan, workload
apply, ECR apply. Both plans must succeed before deletion starts. The workload
jobs use the existing `terraform-ci-apply-dev` OIDC role and `dev` environment;
ECR jobs use `ecr-bootstrap-dev` with the exact main-ref subject. No new IAM role,
AWS keys, or self-hosted worker are required.

The entire workflow holds the shared `aws-dev-deployment` concurrency group,
including the gaps between its four jobs. The jobs do not declare the same group
again, avoiding a self-deadlock. Before starting, finish active Terraform applies
and cancel queued app/infra/rollback/bootstrap runs; a queued apply can otherwise
recreate resources after teardown, or occupy the mutation group while waiting
for an offline worker. Concurrency serializes changes; it does not disable other
workflows or prevent later deployment.

The planning jobs check their own remote state and skip Terraform for missing or
empty states. Plans appear in the job logs. When apply is selected, saved binary
plans pass to the apply jobs as run artifacts with one-day retention; each apply
uses exactly its saved plan, then verifies no managed instances remain in that
state. Without apply selected, both apply jobs are skipped and binary plans are
not uploaded. AccessDenied or malformed state is a failure, never evidence that
infrastructure is absent. The workload plan sets
`lookup_ecr_repository=false` so it can remove remaining workloads even when ECR
was deleted separately. Normal plans retain the default repository lookup.

ECR is deleted only after workloads succeed. If a workload deletion fails, fix
its cause and rerun the workflow; native state locks remain enabled. Never use
`-lock=false` or remove an active lock to force teardown. The repository's absence
is verified afterward, including when its state was missing. An unmanaged existing
repository fails verification rather than being deleted without review. Older
workload states still owning ECR must first complete the documented state handoff.

The current dev configuration deletes RDS without a final snapshot, removes
artifact/access-log bucket contents and object versions, and force-deletes ECR
images. This removes all resources owned by the two Terraform roots; it is not an
account-wide cleanup. It retains the remote state bucket/history, bootstrap IAM
and OIDC resources, and `/dev/github/runner-token` SecureString for future rebuilds.
An offline GitHub runner registration may remain and can be removed separately.
The workflow has been linted and its state checks unit-tested; live teardown via
this workflow has not yet been run.
