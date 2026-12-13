> **Deployment configuration:** load the `dev` settings as described in [../github-dev-configuration.md](../github-dev-configuration.md) before using these commands. IAM JSON sources are templates: render them into `.build/policies/` before pasting or applying. No account-specific `.tfvars` is committed.

# Pre-setup: ECR, initial image and private runner

Run **Pre-setup dev infrastructure** manually from `main`. It uses a GitHub-hosted
Ubuntu runner because the private EC2 runner does not exist yet. This is an
explicit bootstrap exception; normal app build/deploy/migrate jobs still run on
the private worker.

The ECR job uses the existing GitHub OIDC provider and a separate role:
`arn:aws:iam::${AWS_ACCOUNT_ID}:role/ecr-bootstrap-dev`. Its trust requires the immutable
subject `${OIDC_SUBJECT_PREFIX}:ref:refs/heads/main:environment:dev` and
`aud=sts.amazonaws.com`. The configuration job reads non-secret values from
`dev-config`; both AWS write jobs select protected `dev` and require approval.
See the configuration guide for the coordinated trust-hardening procedure.

The runner infrastructure job uses `TF_APPLY_ROLE_ARN` with environment `dev`,
exactly like the main Terraform apply. The ECR-only role receives no additional
permissions. Both roles and their existing OIDC trust must already work.

Before starting, populate the GitHub `dev` variables, set
`enable_github_runner: true` in `TF_SETTINGS_JSON`, and store a valid fine-grained
GitHub PAT in the existing `SSM_RUNNER_TOKEN_PARAMETER` SecureString. The PAT needs
repository Administration read/write for runner registration. Only the instance
reads its value; the workflow receives the parameter path. A new account still
needs the state bucket, OIDC provider and IAM roles created once outside this
workflow. Pre-setup recreates workload infrastructure, not those credentials.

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
No AWS access keys are stored in GitHub. The separate destroy workflow uses a
protected `TF_PLAN_PASSPHRASE` environment Secret for plan encryption.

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
6. On a hosted runner, initializes `infra/envs/dev` using `TF_STATE_KEY`, then
   plans only `module.github_runner` and its network/storage dependencies. A guard
   rejects changes outside those modules, plus any deletion or replacement.
   Separate plan and apply steps apply that exact saved plan.
7. Waits for a healthy ASG instance to appear as SSM Online, then schedules a
   small job on `[self-hosted, Linux, X64, dev]`. That job verifies the configured
   worker name and working Docker. Success proves GitHub registration and job
   execution, rather than just successful EC2 creation.

Cancel stale queued app/infra runs before recreation so they do not start on the
new worker ahead of the intended deployment. After pre-setup finishes, run the
full infrastructure workflow, wait for success, then run app delivery:

```bash
gh workflow run terraform.yml --ref main
# Wait for Terraform dev to succeed before this command:
gh workflow run app.yml --ref main
```

Pre-setup creates no ALB, app ASG, RDS or application SSM documents. The full
Terraform apply creates these; app delivery deploys and runs migrations.
`-target` is an exceptional bootstrap/recovery operation to break the runner
dependency cycle. Always follow it with the normal full-root Terraform plan/apply.
The plan guard also protects against a future module dependency accidentally
bringing database/application changes into pre-setup. Targeting includes
transitive dependencies, as described in the
[Terraform plan documentation](https://developer.hashicorp.com/terraform/cli/commands/plan#resource-targeting).

Bootstrap has its own workflow concurrency group so an app build waiting for an
offline private runner cannot block it. AWS-changing jobs share the mutation
lock with regular infrastructure apply, app deployment and rollback.
If the last verification job stays queued, inspect the instance through SSM:
`sudo tail -n 100 /var/log/cloud-init-output.log` and
`systemctl list-units 'actions.runner.*'`. SSM Online alone does not prove PAT
validity or runner registration. The five-minute verification timeout starts
when a worker picks up the job, not while it waits in GitHub's queue.
If pre-setup rejects a replacement/deletion, inspect it with a full plan from a
hosted runner or your terminal; do not remove the guard to apply it blindly.
A failed scan can leave an empty repository in place; fix the finding and rerun.
A repeat build of an already-published commit can still encounter the existing
immutable-tag protection in the promotion script; use a new fixed commit rather
than overwriting a scanned release.

## State ownership and cleanup

The network, artifact/log buckets and runner keep their original addresses in
`TF_STATE_KEY`. The main Terraform workflow takes over the remaining plan against
that same state; no resource imports, duplicate VPC or runner state are needed.
The hosted destroy workflow already removes this runner and network as part of
workload teardown. Changing the runner launch template does not replace an
existing running worker; plan any worker refresh from outside that instance.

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
