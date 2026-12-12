> **Deployment configuration:** load the `dev` settings as described in [../github-dev-configuration.md](../github-dev-configuration.md) before using these commands. IAM JSON sources are templates: render them into `.build/policies/` before pasting or applying. No account-specific `.tfvars` is committed.

# ECR and initial-image bootstrap

Run **Create ECR and seed image** manually from `main`. It uses a GitHub-hosted
Ubuntu runner because the private EC2 runner does not exist yet. This is an
explicit bootstrap exception; normal app build/deploy/migrate jobs still run on
the private worker.

The workflow uses the existing GitHub OIDC provider and a separate role:
`arn:aws:iam::${AWS_ACCOUNT_ID}:role/ecr-bootstrap-dev`. Its trust requires the immutable
subject `${OIDC_SUBJECT_PREFIX}:ref:refs/heads/main` and
`aud=sts.amazonaws.com`. A configuration job reads non-secret values from `dev`;
the AWS job keeps its existing main-ref OIDC subject. Existing trust relationships
do not need changing just to load these values. See the configuration guide for
the separate, coordinated trust-hardening procedure.

## One-time IAM setup

The role was created using the human `terraform-dev` profile. To recreate/update
it later:

```bash
aws login --profile bootstrap
AWS_PROFILE=terraform-dev bash scripts/setup-ecr-oidc.sh
```

The caller needs only the setup actions in `setup-permissions.json` for that exact
role. BootstrapUser's direct policy currently excludes this new role name; the
human deployment role can manage it. Do not grant those IAM setup actions to the
workflow itself. The role's trust/permissions are reviewable JSON files alongside
this guide. The GitHub identity provider and state bucket must already exist.
No AWS access keys or secret GitHub variables are required.

`permissions.json` grants ECR creation/configuration, image push/pull and cleanup
only for `app-image-dev` in `us-east-1`, plus read/write access to its state object
and native lockfile. It cannot read the workload state or manage IAM, EC2, RDS,
or SSM. `GetAuthorizationToken` requires a wildcard resource; registry operations
remain scoped to the repository ARN. Bucket listing is limited to the one state
bucket, while object access is limited to the ECR state/key.

The existing CI apply role has an additional deny protecting this new role from
IAM modification. The human Terraform role has ECR-state access for inspection
and cleanup; `scripts/policies/terraform-state.json` preserves this on bootstrap
reruns. If configuring a new account, apply the updated CI permission JSON too.

## Run

After committing and pushing the workflow to main:

```bash
gh workflow run ecr-bootstrap.yml --ref main
```

The workflow:

1. Initializes `infra/bootstrap/ecr`, validates it, and plans/applies ECR only.
2. Checks for `latest`. Existing `latest` means it skips the entire image build
   and publication, preserving the deployed version.
3. If missing, runs the Flask test, pip-audit, one amd64 Docker build, and a
   blocking HIGH/CRITICAL Trivy scan of the exported image.
4. Promotes that exact scanned image using `scripts/promote-image.py`, creating
   commit, `v1.N`, and `latest` tags. No deployment or database migration occurs;
   the seed release is not given a `deployed-v1.N` known-good marker.
5. Uploads available scan reports and promotion metadata as workflow artifacts.

Then create the private worker and remaining workload infrastructure through the
separate infrastructure/bootstrap procedure. This workflow does not create VPC,
EC2, ALB, RDS or GitHub runners and does not solve private-runner provisioning.
The role trust and job condition both restrict execution to main. Bootstrap has its own workflow concurrency group so an app build waiting for an
offline private runner cannot block it. Its job still shares the mutation lock
with regular app deployment and rollback.
A failed scan can leave an empty repository in place; fix the finding and rerun.
A repeat build of an already-published commit can still encounter the existing
immutable-tag protection in the promotion script; use a new fixed commit rather
than overwriting a scanned release.

## State ownership and cleanup

ECR now belongs only to `${TF_ECR_STATE_KEY}` in the existing remote state
bucket. `infra/envs/dev` reads it through `data.aws_ecr_repository.application`;
its outputs remain available to older commands. A normal workload destroy now
preserves the repository and seed image. For automated cleanup use the main-only hosted workflow:

```bash
# Preview both destroy plans without deleting resources.
gh workflow run destroy.yml --ref main

# Apply both destroy plans, removing workloads before ECR.
gh workflow run destroy.yml --ref main -f apply_destroy=true
```

The equivalent GitHub Actions **Apply destroy plans** checkbox defaults to
unchecked. Both plans run as separate jobs before any selected applies.

For manual workload-and-image cleanup:

```bash
export AWS_PROFILE=terraform-dev
# Initialize the workload backend as documented in the main README first.
terraform -chdir=infra/envs/dev destroy
terraform -chdir=infra/bootstrap/ecr init -reconfigure -lockfile=readonly \
  -backend-config="bucket=$TF_STATE_BUCKET" -backend-config="key=$TF_ECR_STATE_KEY" \
  -backend-config="region=$AWS_REGION" -backend-config=use_lockfile=true
terraform -chdir=infra/bootstrap/ecr destroy
```

Destroy workloads first. If ECR is already absent, add
`-var=lookup_ecr_repository=false` to workload destroy; otherwise keep the normal
repository lookup.
ECR's `force_delete = true` removes all versions, so rollback is unavailable after
this final cleanup. Retain the state bucket and IAM/OIDC bootstrap identities
until all Terraform work is finished. IAM-role retirement is separate manual
cleanup; the ECR state does not manage the OIDC role.

The last verified workload state was empty after the earlier teardown. If an
older environment still owns ECR in `${TF_STATE_KEY}`, **do not run the new
workflow yet**. Back up the remote state securely, pause other Terraform runs,
and hand off the existing repository without deleting it:

```bash
export AWS_PROFILE=terraform-dev
# Only if this address actually exists in the old state:
terraform -chdir=infra/envs/dev state list
terraform -chdir=infra/envs/dev state rm 'module.ecr.aws_ecr_repository.app'
terraform -chdir=infra/bootstrap/ecr init -reconfigure -lockfile=readonly \
  -backend-config="bucket=$TF_STATE_BUCKET" -backend-config="key=$TF_ECR_STATE_KEY" \
  -backend-config="region=$AWS_REGION" -backend-config=use_lockfile=true
terraform -chdir=infra/bootstrap/ecr import 'module.ecr.aws_ecr_repository.app' app-image-dev
```

The workload `removed` block is an additional safeguard against deleting old
images during configuration upgrades. Never import a repository into two states.
The seed workflow does not automatically adopt an existing unmanaged repository;
import it explicitly after confirming its owner. This avoids silent ownership
changes.
