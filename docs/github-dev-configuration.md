# GitHub dev configuration

Deployment jobs load configuration from protected `environment: dev` through
`.github/actions/dev-config` and `${{ toJSON(vars) }}`. Read-only configuration
jobs in Terraform and pre-setup use `dev-config`, which contains the same 25
non-secret Variables and no Secrets. This lets PR validation read identifiers
without selecting the main-only deployment environment or requesting approval.
Keep the Variables in both environments aligned when changing configuration.
AWS credentials still come only from short-lived OIDC/STS sessions.

Go to **Settings → Environments → dev → Environment variables**. Create these
configuration **Variables**. Example account IDs below are placeholders. Your
previous deployment's actual non-secret values are preserved locally in ignored
`.config/dev.json`; use those values to keep the existing resource names and state
locations. That file contains no RDS password or runner PAT.

| Variable | Example value / purpose |
| --- | --- |
| `AWS_ACCOUNT_ID` | `123456789012` — your AWS account |
| `AWS_REGION` | `us-east-1` |
| `PROJECT_NAME` | `dev_env_infra` — resource tag used by IAM restrictions |
| `TF_PLAN_ROLE_ARN` | `arn:aws:iam::123456789012:role/terraform-plan-dev` |
| `TF_APPLY_ROLE_ARN` | `arn:aws:iam::123456789012:role/terraform-ci-apply-dev` |
| `ECR_BOOTSTRAP_ROLE_ARN` | `arn:aws:iam::123456789012:role/ecr-bootstrap-dev` |
| `TF_STATE_BUCKET` | `terraform-state-dev-123456789012` — existing bucket |
| `TF_STATE_KEY` | `dev/terraform.tfstate` — existing workload state object |
| `TF_ECR_STATE_KEY` | `bootstrap/ecr.tfstate` — separate ECR state object |
| `ECR_REPOSITORY_NAME` | `app-image-dev` |
| `APP_ASG_NAME` | `app-dev` |
| `APP_INSTANCE_ROLE_NAME` | `app-instance-dev` — EC2 role/profile |
| `APP_TARGET_GROUP_NAME` | `app-targets-dev` |
| `ALB_NAME` | `alb-dev` |
| `DB_IDENTIFIER` | `postgres-dev` — RDS instance identifier |
| `DB_NAME` | `appdb` — PostgreSQL database |
| `DB_USERNAME` | `dbadmin` — RDS-managed username; no password here |
| `WORKER_ASG_NAME` | `github-runner-dev` — runner ASG/role/profile |
| `SSM_RUNNER_TOKEN_PARAMETER` | `/dev/github/runner-token` — parameter **name** |
| `SSM_DEPLOY_DOCUMENT` | `app-deploy-dev` |
| `SSM_BOOTSTRAP_DOCUMENT` | `app-bootstrap-dev` — State Manager first-boot document |
| `SSM_MIGRATE_DOCUMENT` | `app-migrate-dev` |
| `ARTIFACTS_BUCKET_NAME` | `artifacts-dev-123456789012` |
| `ACCESS_LOGS_BUCKET_NAME` | `access-logs-dev-123456789012` |
| `TF_SETTINGS_JSON` | Compact JSON object shown below; optional fields use Terraform defaults |

Use this single-line value for `TF_SETTINGS_JSON` to preserve the current dev sizing:

```json
{"db_engine_version":"17","db_instance_class":"db.t3.micro","db_multi_az":true,"db_allocated_storage":20,"db_backup_retention_days":7,"db_skip_final_snapshot":true,"db_final_snapshot_identifier":null,"ami_id":null,"availability_zones":[],"enable_interface_endpoints":true,"enable_github_runner":true}
```

These are the supported tuning fields. Unknown fields, missing configuration,
duplicate state keys and role ARNs for another account fail before AWS access.
`GITHUB_REPOSITORY` is supplied by GitHub itself; do not create that variable.
Do not use the reserved `GITHUB_` or `RUNNER_` prefixes for custom shell settings.
Terraform/tool versions, VPC CIDRs, repository-relative paths, and internal
container/host paths remain ordinary versioned code. Runtime RDS endpoints and
secret ARNs are obtained from Terraform resources rather than entered manually.

**State location must remain unchanged for an existing environment.** Moving
configuration into variables is not a state migration. A different bucket or key
can make Terraform see an empty environment. Keep names ending in `-dev` where
the existing IAM policies require that suffix; review/re-render IAM if names change.
Changing variables does not rename existing AWS resources automatically.

## Secrets

Create **`TF_PLAN_PASSPHRASE`** in `dev` as a strong random secret (at least 43
characters). The destroy workflow encrypts its binary plans with GnuPG AES-256
and integrity protection before uploading artifacts, and decrypts them only in
protected jobs. Keep this key unchanged while encrypted plans may still be used.
Never publish raw binary plans: they contain sensitive state even when console
output hides it. Other credentials remain in their existing stores:

| Credential | Storage and access |
| --- | --- |
| Terraform plan encryption passphrase | GitHub `dev` environment Secret `TF_PLAN_PASSPHRASE`; never a Variable |
| RDS password | RDS-managed AWS Secrets Manager secret; app EC2 role reads it at runtime |
| GitHub runner PAT | AWS SSM Parameter Store `SecureString` at `SSM_RUNNER_TOKEN_PARAMETER`; worker role reads it during registration |
| AWS deployment credentials | Short-lived GitHub OIDC / STS credentials |
| Workflow GitHub token | GitHub's automatically provided `GITHUB_TOKEN`; release-status reporting gets only `deployments: write` plus checkout read access |
| CloudFront origin verification header | Generated by Terraform, marked sensitive, stored in encrypted remote state and the CloudFront/ALB configuration; never in Git or Terraform outputs |

The backend role keeps `AmazonSSMManagedInstanceCore` for Session Manager and
State Manager, but its Terraform-managed runtime secret policy explicitly denies
`ssm:GetParameter*` on all resources. This overrides the managed policy's broad
parameter read access and covers single/batch reads, history, and recursive
parent-path retrieval. The app needs only its exact RDS Secrets Manager secret;
it cannot read the runner PAT or other Parameter Store values. The runner's
separate role retains `GetParameter` on its exact token parameter ARN. Apply the
Terraform change before relying on this isolation in an existing environment;
editing the policy source does not change live IAM.

Do not copy those passwords/tokens into configuration Variables, `TF_SETTINGS_JSON`,
`.tfvars`, an image, user-data, or the example file. The disposable PostgreSQL CI
service's `local-test-only` password is test fixture data, never a project credential.
Configuration Variables are not masked in logs. AWS IDs, names, state paths, SQL
usernames and ARNs identify resources; moving them does not turn them into secrets.

## Local commands and IAM templates

For a new checkout copy `config/dev.example.json` to `.config/dev.json` and fill
in your own settings. For this workspace the ignored file is already populated.
The extra local-only fields `REPOSITORY`, `TF_LOCAL_ROLE_NAME`,
`BOOTSTRAP_PRINCIPAL_ARN` and `OIDC_SUBJECT_PREFIX` are used for manual bootstrap;
they do not need to be added to the GitHub environment.

```bash
eval "$(python3 scripts/configure-dev.py --file .config/dev.json --shell)"
export AWS_PROFILE=terraform-dev
terraform -chdir=infra/envs/dev init -reconfigure \
  -backend-config="bucket=$TF_STATE_BUCKET" \
  -backend-config="key=$TF_STATE_KEY" \
  -backend-config="region=$AWS_REGION" \
  -backend-config=use_lockfile=true
terraform -chdir=infra/envs/dev plan
```

For ECR use `-chdir=infra/bootstrap/ecr` and `key=$TF_ECR_STATE_KEY`. Both backend
blocks are partial; they have no committed account, bucket, key, region or local
AWS profile. Keep local `.tfvars` files out of CI: they override `TF_VAR_*` values.

All JSON policy files under `scripts/policies`, `docs/manual-oidc` and
`docs/ecr-bootstrap` are **templates** containing `${VARIABLE_NAME}` placeholders.
AWS IAM does not expand these placeholders. After loading local configuration:

```bash
python3 scripts/render-policies.py
# Review the rendered files before applying with your administrator identity.
# For example: .build/policies/docs/manual-oidc/app-deploy-permissions.json
```

Use rendered `.build/policies/...` files for AWS CLI `--policy-document file://...`
or paste their contents in the console. Never paste the source templates. The
bootstrap scripts perform this rendering before using a policy. This task does
not alter live IAM policies or existing AWS resources.

## Environment access and OIDC

`dev` requires approval from the repository owner, permits only branch `main`,
and does not allow administrator approval bypass. Self-review is allowed for
**deployment runs**, so the owner can approve their own deployments. This is
different from PR review: GitHub does not permit authors to approve their own PR.
Main therefore requires a PR, passing `App checks` and `Terraform checks`, and
resolved conversations, but zero approvals from another person by owner choice.

The custom OIDC subject includes `repo`, `ref`, and `context`, preserving the
immutable repository IDs. Both write roles require exactly:
`${OIDC_SUBJECT_PREFIX}:ref:refs/heads/main:environment:dev`.
A feature/PR/tag ref or another environment does not match. The read-only plan
role permits main without an environment and PR merge refs; the workflow limits
PR plans to trusted same-repository `feature/*` branches. Forks get hosted tests,
build/scan and validation, with no planned AWS access.

All PR/feature app builds use disposable GitHub-hosted runners. Only main app
builds and trusted main apply/deploy/migrate/rollback jobs use the EC2 runner.
Require workflow approval for **all outside collaborators** and review changes to
workflow definitions before approving an outside run: a PR can edit YAML guards.
The persistent worker has Docker and an AWS instance role, so do not approve
untrusted changes that route work onto it. Environment approvals alone do not
isolate a compromised persistent worker. AWS's metadata-disable environment flag
is not a security boundary against deliberately malicious code.

See [manual IAM setup](manual-oidc/README.md) for the coordinated trust updates.

## Before making the repository public

This change removes concrete deployment values from current executable files and
uses placeholders in documentation/policies. **Existing Git commits still contain
the old identifiers.** They are not credentials, but a requirement to hide them
from the full public history needs a separate, deliberate history rewrite.

Review the complete Git history for real credentials; rotate any exposed token or
password before publication. Review available Actions logs and artifacts too.
Account IDs, ARNs, names and state paths are identifiers, not login credentials;
old commits may still contain them. Keep remote state private. Do not upload raw
saved Terraform plans, even with `sensitive = true`.

For a visibility transition, disable Actions first, publish the audited code,
then configure main protection, `dev` approvals/main-only branches, outside-PR
approval and secret scanning/push protection. Verify them before enabling Actions.
The app is a shared unauthenticated demo: use mock data only. RDS remains private,
but app visitors can read, edit and delete all tasks/notes through its public API.

References: [GitHub configuration variables](https://docs.github.com/en/actions/reference/workflows-and-actions/variables),
[OIDC subject customization](https://docs.github.com/en/actions/reference/security/oidc),
[sensitive Terraform plans](https://developer.hashicorp.com/terraform/cli/commands/plan).

## README release badges

The README reads public GitHub deployment metadata from `daylight-dev-status`.
This is a status ledger, not a workflow execution environment. Do not copy `dev`
Variables or Secrets there. Final protected app/rollback/destroy jobs update it
using GitHub's automatic token; no additional Secret, PAT, IAM policy or AWS
resource is required. See [release reporting](terraform-workflow.md#dynamic-readme-release-status).
