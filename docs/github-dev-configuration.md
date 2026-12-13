# GitHub dev configuration

All five workflows load configuration from `environment: dev` through
`.github/actions/dev-config` and `${{ toJSON(vars) }}`. The action validates the
settings and exports shell variables and matching `TF_VAR_*` inputs. Existing
plan/ECR jobs receive a validated non-secret configuration output from a dev-bound
configuration job, preserving their current ref-based OIDC identities. AWS role
assumption still uses OIDC, with no access keys stored in GitHub.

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

No new GitHub environment **Secrets** are required by these workflows:

| Credential | Storage and access |
| --- | --- |
| RDS password | RDS-managed AWS Secrets Manager secret; app EC2 role reads it at runtime |
| GitHub runner PAT | AWS SSM Parameter Store `SecureString` at `SSM_RUNNER_TOKEN_PARAMETER`; worker role reads it during registration |
| AWS deployment credentials | Short-lived GitHub OIDC / STS credentials |
| Workflow GitHub token | GitHub's automatically provided `GITHUB_TOKEN` with job-scoped permissions |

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

Pure app tests, dependency audits, image scans and Terraform validation run
without `dev`. Fork PRs cannot reach the AWS jobs or the self-hosted runner.
Trusted same-repository feature PRs may still run a read-only Terraform plan;
its configuration job selects `dev`, but the plan job itself retains its existing
OIDC subject. If you add environment branch restrictions/reviewers, account for
the configuration job. Environment rules apply to every job selecting `dev`,
including the configuration reader.

This refactor preserves the environment bindings of the AWS jobs: apply/app/
migration/rollback/workload-destroy jobs use `dev`; plan and ECR jobs receive only
configuration outputs and keep their existing OIDC identities. The configuration
reader has `contents: read` and no OIDC permission. No IAM trust update is required
solely to externalize these values. The prepared hardened trust templates use
the explicit custom OIDC claim keys `repo` and `ref`
(`docs/manual-oidc/github-subject.json`). With that customization, subjects remain
`${OIDC_SUBJECT_PREFIX}:ref:refs/heads/main` or the permitted PR merge ref even
when a job selects an environment. Set `OIDC_SUBJECT_PREFIX` to your verified
immutable prefix from GitHub, not to the example IDs.

If separately applying the prepared hardened trust templates, verify the actual
GitHub subject configuration and live IAM trusts. If the coordinated repo/ref
configuration has not been applied yet, follow
`docs/manual-oidc/README.md`: update all affected role trusts (including ECR) before
enabling the GitHub customization. Until then, the default environment subject is
different from a main-ref subject. Avoid widening trust to wildcard repositories
or refs to work around a mismatch. No live trust is changed automatically here.

## Before making the repository public

This change removes concrete deployment values from current executable files and
uses placeholders in documentation/policies. **Existing Git commits still contain
the old identifiers.** They are not credentials, but a requirement to hide them
from the full public history needs a separate, deliberate history rewrite.

Review the complete Git history for real credentials; rotate any exposed token or
password before publication. A targeted scan is not a guarantee that every secret
format has been detected. Review old Actions artifacts/logs too: plans, deployment
metadata and URLs can contain resource details. Keep remote state and all real
credential files private. Configure the planned GitHub protections before exposing
the self-hosted CI setup publicly. This task does not change repository visibility,
rewrite Git history, publish artifacts, or run an AWS deployment.

References: [GitHub configuration variables](https://docs.github.com/en/actions/reference/workflows-and-actions/variables),
[vars context](https://docs.github.com/en/actions/reference/workflows-and-actions/contexts#vars-context),
[OIDC subject customization](https://docs.github.com/en/actions/reference/security/oidc).
