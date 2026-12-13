# Terraform workflow walkthrough

## Recreate from zero: current execution order

1. Run **Pre-setup dev infrastructure** (`ecr-bootstrap.yml`) on `main`. Hosted
   jobs create ECR, seed a scanned image, and create the private runner plus its
   network/storage dependencies. The last job executes on the worker to verify
   registration and Docker. See [pre-setup prerequisites and details](ecr-bootstrap/README.md).
2. Run **Terraform dev** (`terraform.yml`) and wait for its full apply to finish.
   It uses the same workload state and adds RDS, ALB, the application ASG and
   managed SSM documents. This workflow contains no application build/deploy.
3. Run **App dev** (`app.yml`): test/audit, build, scan, publish, SSM deploy,
   migrate/seed, readiness check and known-good release marker.

The runner stays in the workload state; only its initial targeted apply runs
on a hosted machine. The full infrastructure workflow uses the private runner.
State bucket, IAM/OIDC and the PAT SecureString remain one-time prerequisites.
Branch protections and required-reviewer enforcement are deferred until the
repository is public; an `environment: dev` declaration alone is not an approval.

The detailed sections below retain the earlier combined-workflow walkthrough;
use this order and the later **Workflow separation** section for current operation.

The workflow is `.github/workflows/terraform.yml`. It implements the Terraform
portion of the attached GitLab contract using GitHub Actions terminology:
merge request → pull request, job `needs` → job `needs`, manual deployment → a
protected GitHub environment. App tests, dependency auditing, a private-worker
Docker build and a blocking image scan precede Terraform. Approved main apply promotes the scanned artifact to ECR; SSM container replacement with local rollback follows promotion. Migrations,
persistent release rollback, and the full feature-push contract remain.

## One-time setup before the first run

Follow [manual AWS IAM setup](manual-oidc/README.md). It provides exact JSON for
the already-verified repository prefix and both roles, plus GitHub environment
settings. The OIDC provider and roles are manually managed outside Terraform.
There is no additional bootstrap state or role-provisioning script.

The runner and ECR image must already exist before the workload workflow can run.
Protect `main` with required PR review and Terraform status checks. Use `feature/*`
branches. Fork PRs receive validation only; trusted same-repository feature PRs
receive state access through the read-only role. GitHub's default PR subject does
not contain the source branch: `feature/*` is a workflow condition, not an IAM
subject restriction. The apply subject names environment `dev`, so main-only
deployment restrictions on that environment are essential.

## When it runs

- A pull request targeting `main` runs validation. Same-repository PRs from
  `feature/*` also run a read-only plan.
  Forks receive validation only: no OIDC job and no private runner access.
- A merge/push to `main` runs validation and a read-only preview plan, then queues
  the apply job behind the `dev` environment's approval gate.
- **Actions → Terraform dev → Run workflow** lets you retry on `main`, for example
  after fixing IAM or runner availability. Selecting another branch runs only
  validation. The workflow must be on the default branch for the button to appear.
- App-only changes also run these checks, usually producing a no-change Terraform
  plan. There are no path filters: required checks must not remain pending on
  app-only PRs. There is no separate feature-push trigger, avoiding duplicate
  push/PR Terraform runs.

## Top-level settings

`permissions: contents: read` gives checkout read access to repository contents.
Only the AWS jobs add `id-token: write`, which allows requesting a GitHub OIDC
identity token; it does not itself grant AWS write access.

`concurrency` groups runs by PR number or branch. `cancel-in-progress: false`
avoids interrupting a running apply when another commit arrives. GitHub may
replace a pending run with a newer one; it is not a FIFO deployment queue.
S3's native state lock still protects Terraform writes, including against local
Terraform commands outside GitHub Actions.

`TF_VERSION` pins the CLI to the locally used 1.15.8. `TF_IN_AUTOMATION` removes
interactive hints; `TF_INPUT=false` makes missing configuration fail instead of
waiting for input. `AWS_REGION` selects `us-east-1`. The metadata-disable flag
prevents an AWS credential fallback to the runner's instance profile if OIDC
fails. OIDC still injects temporary `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`
and `AWS_SESSION_TOKEN` environment variables: these are short-lived STS values,
not long-lived keys stored as GitHub secrets.

Workflow defaults set `working-directory: infra/envs/dev` and Bash for all shell steps. `uses:` steps
run in the workspace rather than inheriting that shell directory. Bash is
explicit, so pipes and error handling behave consistently. Timeouts stop stuck
jobs, while the two-hour apply STS session outlasts its 90-minute timeout.
Actions use readable version tags; update them deliberately when upgrading dependencies.
`.github/actionlint.yaml` declares `dev` as our custom runner label for the linter.

## Job 1: Format and validate

`runs-on: ubuntu-24.04` uses a fresh GitHub-hosted VM, so PR-controlled Terraform
never runs on the persistent Docker-enabled worker with artifact/ECR permissions.
It receives no AWS credentials. Checkout uses `persist-credentials: false` so
Git does not retain the GitHub token in repository configuration.

`setup-terraform` installs the pinned CLI. Its wrapper is disabled so commands
and output extraction use the actual Terraform binary directly.

- `fmt -check -recursive ../..` checks all Terraform under `infra`, failing on
  formatting differences without editing files.
- `init -backend=false` downloads modules/providers without opening AWS state.
- `-lockfile=readonly` requires the committed provider lock file to be correct;
  the pipeline cannot silently update provider selections/checksums.
- `validate` checks Terraform syntax, references, and provider resource schemas.
  This does not check AWS permissions, quotas, image existence, or boot success.

No cache is configured yet. Correctness comes from the committed lockfile, and
fresh PR jobs avoid sharing writable provider binaries with privileged deploys.

## Job 2: Read-only plan

`needs: validate` means the job starts only after validation succeeds.
`if:` admits trusted same-repository `feature/*` PRs and `main` runs.

`configure-aws-credentials` obtains a GitHub JWT and calls AWS STS
`AssumeRoleWithWebIdentity`. AWS validates issuer, audience, subject, and role
trust, then returns temporary role credentials. `allowed-account-ids` checks the
account; the session name includes the run ID for auditability.
`unset-current-credentials` clears pre-existing environment credentials first.

`init` supplies bucket, state key, region, and `use_lockfile=true`. It deliberately
omits the local `profile=terraform-dev`: the workflow uses its OIDC credentials,
not your Mac's `~/.aws/config`. Backend secrets/state are never committed.

`plan -lock=false` reads the current state and AWS resources, but does not acquire
an S3 lock (the plan role cannot write one). It previews changes without deploying.
`tee` saves the readable output and displays it; `pipefail` preserves Terraform
failure even if `tee` succeeds. No binary plan or JSON state is uploaded.

`upload-artifact` attaches `terraform-plan.txt` to the workflow run linked from
the PR's checks. Its unique name includes the run and attempt; retention is three
days. Readable plans can still reveal infrastructure details, so don't put
secret values in Terraform. The artifact is a review aid, not an apply input.

## Job 3: Approved apply

`needs: plan` requires a successful preview. Its `if:` excludes every PR and every
non-main ref. `runs-on: [self-hosted, Linux, X64, dev]` selects your EC2 worker.
It will remain queued if that runner is offline or its labels differ.

`environment: dev` creates the deployment association and, once configured,
requires approval before any job steps execute. Its URL comes from the actual
Terraform ALB output after apply. The AWS role trusts the environment subject,
not a wildcard branch or PR. GitHub environment rules enforce main-only use.

On the persistent worker, `rm -rf .terraform` removes cached backend metadata and
providers from earlier runs; it does not delete AWS state or the committed
`.terraform.lock.hcl`. Init then selects the same S3 backend using OIDC.

After approval, separate plan and apply steps generate a **fresh main plan**, with a five-minute wait
for the S3 lock, and applies that exact saved plan. It intentionally does not
apply a PR artifact: the merge commit and state may have changed. Approval
therefore authorizes planning/applying the main commit; it is not approval of an
immutable pre-approval binary plan. A future stricter flow could store a protected
main plan and require approval of that exact artifact.

`terraform apply deploy.tfplan` needs no `-auto-approve` because supplying the
saved plan is explicit authorization. Terraform updates state and releases its
lock afterward. A stale plan fails rather than silently applying against newer
state. On failure, inspect the run; never force-unlock without checking whether
another Terraform operation is running.

The URL step prints the CloudFront HTTPS URL into the job summary and the
environment link. Release/readiness checks use that entry point too; the ALB
origin is restricted. See [HTTPS setup and rollout](https.md).
The final curl checks `/health`, retrying while the app becomes healthy. This
does not prove the DB is integrated or that the GitHub runner registered correctly.
The `always()` cleanup removes the local plan and backend cache even after failure;
these files can contain sensitive values. It does not run `terraform destroy`.

## Current limits and teardown

- The runner belongs to the same state it applies. Replacing its own launch
  template/ASG, its IAM role, or its network can interrupt the workflow. Bootstrap
  or repair these runner resources through hosted pre-setup or locally; a separate runner state/lifecycle is
  the next improvement before unattended runner-infrastructure updates.
- Do not destroy this environment from that same worker. Run final teardown from
  your terminal, keep the remote backend until completion, and remove the CI IAM
  roles manually in IAM after workload teardown. Remove their inline policies
  and managed-policy attachments before deleting the roles. Remove the OIDC
  provider separately only if no other workflows use it.
- ECR must already contain `latest` before the first app instances start. The
  workflow promotes the scanned image after apply and deploys it through SSM;
  an image-only change does not require an ASG refresh.
- `ami_id = null` tracks the latest Ubuntu AMI and may produce a new plan when
  Canonical publishes an image. Pin it when you want stable, unchanged plans.
- Configure both the GitHub environment and manually-created OIDC roles before merging this file;
  otherwise the workflow will fail or queue. No GitHub/AWS settings are changed
  automatically by adding these local files.

References:
[GitHub OIDC in AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws),
[deployment environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments),
[self-hosted runner security](https://docs.github.com/en/actions/reference/security/secure-use),
[AWS credentials action](https://github.com/aws-actions/configure-aws-credentials).

## Small-worker memory and replacement

The private worker has 1 GiB RAM and 2 GiB persistent swap on encrypted EBS.
Terraform plan/apply steps use `-parallelism=2`. If a job is canceled unexpectedly,
check kernel OOM logs before increasing workflow timeouts. A successful swap setup
is visible in `swapon --show` and `free -h` through SSM.

Runner launch-template changes affect future instances without automatically
refreshing the worker ASG. Refresh it from outside CI after active jobs finish;
otherwise Terraform could terminate the instance executing its own apply. App
instance refresh behavior is unchanged. Changes to the runner's network or IAM
still need care because this state also owns its execution infrastructure.

## Application quality gates

`test` and `dependency_audit` run in parallel with Terraform validation on fresh
GitHub-hosted machines. Both use Python 3.12 and cache pip downloads by
`app/requirements.txt`. The test job executes the existing Flask unittest. The
pinned pip-audit 2.10.1 audits requirements including resolved dependencies, fails
on known vulnerabilities or collection errors, and uploads a JSON report even
when the audit fails. No ignore list or continue-on-error bypass is configured.

After tests and audit pass, `build` runs only for trusted same-repository
`feature/*` PRs or main, using the private EC2 worker. Fork code is never assigned
to that worker. The checked-out app commit is the PR head SHA (main uses its
commit SHA); the local image gets a 12-character SHA tag and full commit label.
Docker builds once for linux/amd64. It saves a tar archive and `image.json` commit
metadata as a three-day GitHub Actions artifact, then removes its exported files
and image tag from the worker. Docker's build cache remains available on disk.

`image_scan` explicitly depends on `build`, downloads that run's image artifact,
and scans the tar with Trivy. It uses a hosted VM so the vulnerability database
and scan do not compete for the small private worker's memory. Both OS and library
vulnerabilities are checked; HIGH/CRITICAL findings fail the job, including findings
without a fix. The JSON report is uploaded even on failure. The Trivy database
is downloaded for the scan; cached database reuse is disabled in this first version.

Terraform `plan` depends on validation, tests, dependency audit and image scan.
Any failed gate blocks plan and therefore apply. Fork PRs receive tests/audit and
Terraform validation only; private build/scan/plan/apply are skipped. There is still
no separate feature-push trigger until a PR is opened.

After successful approved main apply, promotion uploads this exact scanned image
to ECR. The SSM step now replaces existing app containers; before that step the app remains on its
previously pulled image until a separate deployment/instance refresh occurs.

The original Debian-based image failed the strict scan. The Dockerfile now uses
Python 3.12 on Alpine 3.24 and applies apk security updates. The replacement passed
local non-root endpoint checks and Trivy 0.77.0 with zero HIGH/CRITICAL findings
at verification time. Future vulnerability database updates can still block it;
no unfixed-vulnerability exclusion or scan bypass was added.

## Promote the scanned image after approved main apply

Apply directly declares `build` and `image_scan` in its `needs`, downloads that
run/attempt's archive into a temporary directory and calls `scripts/promote-image.py`.
The approved environment's OIDC credentials authorize ECR operations; PRs never
enter this job. No additional job or second approval gate is introduced.

Build metadata records the full source SHA, image config ID and archive SHA-256.
Promotion checks those fields, the loaded image's revision label and linux/amd64
architecture before publishing. Default Buildx attestations are disabled for this
single-platform archive so the registry manifest represents the scanned image.

The first upload uses the 12-character commit tag. An existing commit tag is
accepted only when its config ID matches; a different build fails rather than
silently replacing an immutable tag. ECR's manifest is checked against the local
config ID after upload. Version selection starts at `v1.0` and increments the
highest existing `v1.N` number. An already-versioned digest reuses its version on
retry. ECR adds the version and `latest` tags to the same manifest without another
build or layer upload. The workflow's serialized main runs avoid CI version races;
an external concurrent version-tag creator causes a collision failure, not an
overwrite.

The Docker registry password is passed over stdin and stored only in a temporary
Docker config deleted on exit. Loaded/tagged images are removed afterward. No AWS
or GitHub token is written into the archive or publication metadata. The final
`promotion.json` records commit, version, digest and immutable image URI; it is
uploaded as a 30-day artifact and printed in the job summary. The exact URI is
used by the following SSM deployment step, without requiring a Terraform
image variable.

Publishing `latest` is not deployment of the new version to existing containers.
The existing `/health` step checks availability of the currently running app;
version-aware post-deploy verification will be added with the SSM deployment job.
Keep the one-time ECR/image/runner bootstrap sequence: the app ASG cannot boot
from an empty registry before promotion at the end of the first full apply.

## Deploy the promoted image through SSM

Terraform owns the private, regional `app-deploy-dev` and `app-migrate-dev`
Command documents in `infra/envs/dev/ssm.tf`. Their content is reviewed in Git and
published by the infrastructure workflow. Publishing a document does not execute
it. The app/rollback workflows invoke the published deployment document; the
migration job invokes the migration document. Find them in AWS Systems Manager
under **Documents → Owned by me**, in `us-east-1`.

The documents use schema 2.2, Linux preconditions and `ENV_VAR` string parameters.
The image parameter accepts only a digest in our configured ECR repository.
Document code is fixed by Terraform: there is no caller-supplied `commands`
parameter. The migration document embeds the RDS endpoint and secret ARN from
Terraform; the caller supplies only the image digest and base64-encoded SQL map.
Base64 is transport encoding, not encryption; no password is in either document.
The deployment document also writes the non-secret `/etc/app-dev/runtime.env`
metadata and passes it to Docker. The application retrieves its own RDS password
in memory using its instance profile; it is never included in that env file.
An up-to-date SSM Agent supporting `ENV_VAR` interpolation is required (at least
3.3.2746.0); the earlier verified agent 3.3.4793.0 supports it.

Cloud-init now only installs/starts SSM on Ubuntu. Terraform creates the
`SSM_BOOTSTRAP_DOCUMENT` command document and a State Manager association targeting
the backend's Name/Environment/Project tags **before** creating the app ASG.
The association applies to each new managed backend instance and installs Docker,
AWS CLI, Python/PostgreSQL client dependencies, the RDS CA bundle and non-secret
runtime configuration, then starts ECR `latest` by its resolved digest. Existing
containers keep their selected release on association re-runs. The script shares
the deployment lock with normal app delivery. `scripts/bootstrap-app.sh` is the
versioned source, embedded in the Terraform-published document.

The association deliberately does not wait for success during its creation:
the app instances do not exist yet, and ASG creation subsequently waits for
healthy ALB targets. Waiting for instances in the association while making ASG
depend on it would create a deployment deadlock. Normal app delivery and migrations
remain separate documents/jobs. The SSM document cannot install its own missing agent.
After apply, `scripts/check-app-bootstrap.py` requires a successful execution of
the association's current version. ALB health alone can recover after a failed
bootstrap check, so it is not sufficient evidence of State Manager success. A
failed execution prints bounded command output and fails the infrastructure job.
Instances need their SSM instance profile and HTTPS connectivity to SSM via NAT
or interface endpoints. The existing app role supplies ECR pull and DB-secret
read access; callers do not pass AWS credentials or passwords.

### First rollout of the documents

Use an IAM administrator identity for the following one-time policy setup. The
existing CI role cannot update its own permissions. Create a **customer-managed**
document-management policy: the human deployment role is already close to IAM's
combined inline-policy size limit, so do not append this JSON as another inline
policy. This policy manages our three documents and tagged bootstrap association;
it does not allow sharing documents publicly or generic shell commands.

```bash
aws iam create-policy \
  --policy-name ssm-document-management-dev \
  --policy-document file://.build/policies/docs/manual-oidc/ssm-document-management.json

aws iam attach-role-policy \
  --role-name terraform-ci-apply-dev \
  --policy-arn arn:aws:iam::${AWS_ACCOUNT_ID}:policy/ssm-document-management-dev

aws iam attach-role-policy \
  --role-name terraform-deploy-dev \
  --policy-arn arn:aws:iam::${AWS_ACCOUNT_ID}:policy/ssm-document-management-dev

```

If the managed policy already exists, inspect it and update its default policy
version as needed instead of recreating it. The updated application-command inline
policy allows `SendCommand` and `DescribeDocument` only for the two custom document
ARNs, and command targets must carry the app's Name/Environment/Project tags.
Remove any older attached policy that still grants generic `AWS-RunShellScript`
execution. The infrastructure and app jobs currently share the CI role; separate
app-only and infrastructure roles would further restrict who can edit documents.

Deploy in two steps: first publish the document resources through the Terraform
workflow, then activate/run the updated app callers. For the first rollout, pause
app/rollback delivery and finish any in-flight runs before changing permissions.
Disable these workflows before merging the document/caller changes, publish the
documents through the infrastructure workflow, then replace the command policy
and re-enable delivery:

```bash
gh workflow disable app.yml
gh workflow disable rollback.yml
# Merge the document/caller changes and wait for their Terraform apply.
# If no infrastructure run was triggered, dispatch it explicitly:
gh workflow run terraform.yml --ref main

# After the Terraform apply succeeds, use the IAM administrator identity:
aws iam put-role-policy \
  --role-name terraform-ci-apply-dev \
  --policy-name app-deploy-permissions \
  --policy-document file://.build/policies/docs/manual-oidc/app-deploy-permissions.json

gh workflow enable app.yml
gh workflow enable rollback.yml
gh workflow run app.yml --ref main
```

Replace the existing `app-deploy-dev` policy rather than adding another copy of
its old generic allow. App delivery must wait until Terraform finishes. Later,
changes to `deploy-app.sh`, `migrate-db-remote.py` or the document templates also
require an infrastructure apply before app delivery. These embedded script paths
now trigger the Terraform workflow. SQL-only additions remain app changes and
do not require a document update. Do not rely on independently triggered Terraform
and app workflows executing in any particular order.

Terraform creates a new document version on content updates and promotes it to
the default. Each caller resolves that default to a numeric version and sends
that specific version. Deployment metadata records the document name/version
alongside the image digest for later inspection. Updating a document changes
future executions; it does not run a deployment or change the image by itself.
The workload destroy also deletes these documents. Their IAM management policy
is retained with the other bootstrap identities.

The workflow calls `scripts/deploy-app.py` after promotion. It waits up to 20
minutes for an app ASG refresh to finish and the single healthy instance to be
online in SSM. It invokes `app-deploy-dev` with the immutable image URI, then waits
for command completion. Only app-tagged instances are allowed targets.
The GitHub worker sends the command; the app instance uses its own instance role
to pull the image. No SSH or stored AWS keys are needed.

The Ubuntu script waits for cloud-init, locks against simultaneous deployments,
pulls the immutable promoted digest, and preserves the old container while
starting its replacement with the existing Docker restrictions. A local health
check and image-ID comparison must pass. On failure it restores the old
container and fails the workflow. On success it removes the old container;
the workflow then checks the public ALB health URL. The single-instance setup
has brief downtime during replacement. An ALB-check failure does not currently
trigger rollback. Rollback covers normal command errors, not instance loss or
forced process termination.

New instances still boot from ECR `latest`. A failed deployment does not move
that tag back; inspect the previous release before replacing instances after a
failure. This is container rollback, not a persistent release rollback.

The `app-deployment` workflow artifact retains the instance ID, SSM command ID,
document name and numeric version, image URI and final command status for 30 days.
If polling times out, its status
is `PollingTimedOut`; inspect that command in SSM before retrying because the
remote command may still be running. Successful commands are also linked by ID
in the job summary. Local tests exercise successful replacement and restoration
of the previous container after either startup failure or health-check failure,
using simulated host commands rather than changing AWS resources.

## Workflow separation

The implementation now uses two independent workflows. The preceding combined
flow describes the earlier implementation; use this split for current operation:

- `terraform.yml`: infrastructure paths only, validate → read-only plan → approved
  Terraform plan/apply. No application build, promotion, or SSM deployment.
- `app.yml`: application and deployment script paths only, tests/audit → build →
  image scan → approved promotion/SSM deployment/ALB health. No Terraform commands
  or state-bucket access. Resource names are configured in its workflow env.

Both support manual dispatch from main. A change touching both sets of paths
triggers both workflows; their mutation jobs are serialized by the shared
`aws-dev-deployment` concurrency group, but no execution order is guaranteed.
For first provisioning, run infrastructure bootstrap before app delivery.
The app job currently reuses the existing deployment role and `dev` environment;
a separate app-only IAM role can narrow AWS permissions later.

## Migrations and manual rollback

App delivery now has a separate main-only `migrate` job after deployment. It
explicitly downloads the deployment and promotion artifacts, invokes SSM on the
same backend instance, verifies that it still runs the deployed digest, then
executes numbered SQL migrations. The backend alone reads the RDS managed secret.
Build/deploy jobs expose their uploaded artifact IDs as job outputs. Consumers
download those exact IDs instead of computing names from their own run attempt.
This lets a scan, deployment or migration job be re-run without looking for an
artifact that its successful producer never uploaded in the new attempt. Empty
artifact references fail before download. Artifact expiry still requires a fresh
workflow run. See [GitHub artifact IDs](https://github.com/actions/download-artifact#download-artifacts-by-id).
After the schema is ready, the document runs `flask seed-demo` inside the deployed
container. A transactional marker makes sample-data insertion a one-time action.
The final mark-good check uses `/ready` to verify DB access/schema; deployment and
ALB instance liveness continue to use `/health` so migrations can run after boot.
Apply the new backend IAM policy through Terraform before running this job.
After migrations and health succeed, an immutable `deployed-v1.N` ECR marker
records that the release passed. An unsuccessful release is not marked.

`rollback.yml` is manually dispatched on main with an explicit version. It accepts
only versions with a matching successful marker, reuses `deploy-app.py`, and moves
`latest` only after health succeeds. It does not run Terraform or downgrade the
schema. The app and rollback workflows share a release-level concurrency group;
mutation jobs also share the existing infrastructure deployment group. This does
not guarantee ordering for infrastructure/app workflows triggered together.
See README for bootstrap permissions, the migration rationale, commands, and
rollback demonstration steps. No GitHub protection rules are installed by these
workflow changes; repository protection has been deferred by user choice.

## Hosted pre-setup workflow

`ecr-bootstrap.yml` creates ECR and seeds its first image using the dedicated
ECR role/state, retaining an existing `latest`. A second hosted job uses the
normal apply role to create `module.github_runner` and its dependencies in the
existing workload state. The guarded targeted plan refuses app/database changes
or deletions/replacements. The worker must then execute a verification job.
For prerequisites, state handoff and cleanup, see
[pre-setup](ecr-bootstrap/README.md). Normal app build/deploy/migrate remain
on private runners; bootstrap on hosted runners is an explicit exception.

## Hosted destroy workflow

`destroy.yml` is manual and main-only. Its `apply_destroy` boolean input appears
as an unchecked **Apply destroy plans** checkbox. By default it runs workload and
ECR plan jobs, then skips both apply jobs. When checked, both plans must succeed
before the workload apply runs; ECR apply follows successful workload teardown.
Saved plans pass between jobs as artifacts retained for one day, only when apply
is requested. Checking the box authorizes deletion for that run, without another
approval prompt. All four jobs use hosted runners. Workloads use the current CI
role/environment; ECR uses the ECR-only role with no environment context.
Holding `aws-dev-deployment` at workflow level prevents overlapping mutation jobs
between those two states.
Do not repeat that group at job level in this workflow. Finish active applies
and cancel queued delivery runs before teardown; they could recreate resources
once the shared lock is released. State/lockfiles and IAM/OIDC bootstrap remain.
See README for deletion scope, repeat-run behavior and the exact dispatch command.

## SSM and RDS rollout verification — 13 December 2026

The [infrastructure rollout](https://github.com/lisovska-a/dev_env_infra/actions/runs/49046268090)
published the bootstrap, deployment and migration documents. Minimal cloud-init
starts SSM; the State Manager association installs Docker and starts the backend.
The post-apply check requires success for the current association version and
the instances currently in the app ASG, so an earlier instance's success cannot
hide a pending or failed replacement.

The [app delivery and migration-only rerun](https://github.com/lisovska-a/dev_env_infra/actions/runs/49046986976)
passed. On the rerun, both numbered SQL files reported `Already applied`, and
the seed command reported `Starter data was already added; nothing changed.`
The rerun reused the successful producer jobs' artifact IDs.

A forced backend instance replacement then completed successfully. The new
instance registered with SSM, completed bootstrap document version 2, and served
`/ready` with `database: connected`. A note created before replacement survived
in RDS and was removed after verification; the ten starter tasks and three
starter notes remained. RDS was private, encrypted, Multi-AZ with its standby in
the second AZ, and configured with seven-day automated backup retention.
These checks cover bootstrap, database access and data persistence; HTTPS,
repository publication and GitHub protection rules remain separate work.
