# Dev workflows

Infrastructure and app delivery are separate. There are five entry points:

| Workflow | Purpose | Runner |
| --- | --- | --- |
| `ecr-bootstrap.yml` | Create ECR, publish a scanned seed image, create/verify the private runner | Hosted bootstrap, private verification |
| `terraform.yml` | Validate, preview infrastructure, approved main apply | Hosted validation/plan, private apply |
| `app.yml` | Test, audit, build once, scan, approved promotion/deploy/migrate | Hosted PR/feature validation, private main build/deploy |
| `rollback.yml` | Redeploy an explicitly selected known-good release | Private, main only |
| `destroy.yml` | Preview teardown; optionally apply the exact saved plans | Hosted, main only |

## Recreate from zero

One-time prerequisites remain outside workload Terraform: the private state
bucket, GitHub OIDC provider/roles, GitHub configuration and a valid runner PAT in
SSM SecureString. Use [configuration](github-dev-configuration.md) and
[manual IAM](manual-oidc/README.md). The RDS password stays in Secrets Manager.

1. Dispatch **Pre-setup dev infrastructure** on main and approve its `dev` jobs.
   It creates ECR/seed image, then the runner/network/storage in workload state.
   The guarded `-target=module.github_runner` bootstrap is followed by a full apply.
2. Dispatch **Terraform dev**, inspect the read-only plan, approve apply and wait
   for SSM bootstrap and HTTPS health verification.
3. Dispatch **App dev**, inspect test/scan results and approve deployment/migration.

```bash
gh workflow run ecr-bootstrap.yml --ref main
# Wait for success and the private runner to be online.
gh workflow run terraform.yml --ref main
# Wait for success before app delivery.
gh workflow run app.yml --ref main
```

A change touching both app and infrastructure paths can trigger both workflows.
Their mutation jobs share `aws-dev-deployment`, but that is serialization, not a
pipeline ordering guarantee. Follow the explicit order during recreation.

## Branch contract and required checks

PRs to main run app tests, pip-audit, a hosted image build/Trivy scan, and Terraform
format/init-without-backend/validate on every path. Trusted same-repository
`feature/*` PRs additionally run a read-only infrastructure plan. Fork PRs receive
no planned AWS job or private runner execution. Every outside contributor's run
requires approval; review modified YAML before approving a run.

App-path pushes to `feature/**` run tests and a hosted image build without
publishing/deploying. Main app-path pushes use the private worker for the build,
then a hosted scan and protected deployment/migration. Main infrastructure-path
pushes run validation/plan and protected apply. Manual dispatch also supports
main; a non-main dispatch cannot deploy.

Main protection requires a PR, current-base `App checks` and `Terraform checks`,
resolved conversations, no force pushes/deletion, and applies to administrators.
The aggregate jobs use `always()` and explicitly reject failed/skipped required
predecessors, so an upstream failure cannot become a successful skipped gate.

The sole owner chose **zero required approvals from another person**. GitHub
cannot accept the author's own PR approval; the owner can merge their own PR
once required checks pass. This does not provide independent code review.

## Environments and AWS identity

`dev-config` contains only the same non-secret configuration Variables as `dev`.
It has no Secrets or AWS write identity and lets configuration jobs serve PRs
without a deployment gate. Keep both sets of Variables synchronized.

Protected `dev` requires the owner's manual approval, permits only branch main
(no tags), and disables administrator approval bypass. Deployment self-review is
allowed intentionally: the owner can approve their own workflow runs. Apply,
app deployment/migrations, rollback, ECR mutation and destroy jobs select `dev`.
The destroy checkbox is an additional input, not a replacement for approval.

OIDC subjects include immutable repository identity, ref and context. Write roles
require exactly `${OIDC_SUBJECT_PREFIX}:ref:refs/heads/main:environment:dev`.
The read-only plan role accepts main without an environment or PR merge refs;
workflow filters limit intended PR plans to trusted contributors. All AWS jobs
use `id-token: write`, `allowed-account-ids`, `audience: sts.amazonaws.com`, and
short-lived STS credentials. There are no long-lived AWS keys in GitHub.

`AWS_EC2_METADATA_DISABLED=true` avoids accidental SDK fallback to the worker's
instance role, but it does not prevent hostile code from directly reaching IMDS.
PR/feature builds therefore use disposable hosted workers. Do not approve outside
workflow changes that route untrusted code to a persistent Docker-enabled worker.
The worker's role has S3/ECR access and can fetch the runner PAT for registration.

## Terraform init, plan and apply

Terraform 1.15.8 and committed multi-platform provider lock files keep installation
repeatable. `init -backend=false -lockfile=readonly` validates without state/AWS.
Read-only plans initialize the S3 backend with environment Variables and native
`use_lockfile=true`; no local AWS profile is used in CI. PR plans use `-lock=false`
because the read-only role cannot create a lock, and upload only readable text.

Approved main apply clears cached backend configuration, initializes remote
state, creates a fresh binary plan with `-lock-timeout=5m`, and applies that exact
local plan. It never uploads the binary plan or state. `-parallelism=2` and the
worker's encrypted 2 GiB swap reduce t3.micro memory pressure. Locking remains on
for mutation operations. The worker is not replaced by its own Terraform apply;
refresh it from outside after jobs finish when its launch template changes.

After apply, `check-app-bootstrap.py` verifies the current State Manager association
version succeeded on the current backend instances. The workflow publishes the
CloudFront HTTPS URL from Terraform outputs and checks `/health`.

## Deploy the promoted image through SSM

Build produces the image archive/metadata once. Downstream jobs consume exact
artifact IDs, so partial reruns do not guess names from a new `run_attempt`.
A HIGH/CRITICAL Trivy finding or pip-audit vulnerability blocks deployment.
Promotion verifies archive checksum, commit/image config/architecture, then adds
SHA, incrementing `v1.N`, and mutable `latest` tags to the same ECR manifest.
It never rebuilds the scanned artifact. Only approved main jobs publish/deploy.

Terraform publishes custom bootstrap, deploy and migration documents from
`infra/envs/dev/ssm.tf`. Minimal Ubuntu cloud-init installs/starts SSM. State
Manager then installs runtime dependencies and starts the application, preserving
an existing release when the association runs again. Deploy callers pass an
allowed repository digest to the document, pinned to its numeric default version.
The document replaces the container and restores the old one on startup failure.

### First rollout of the documents

Attach scoped document-management permissions to both Terraform deployment roles
and custom-document SendCommand permissions to the CI role; see manual IAM.
Run Terraform dev before app delivery. App callers use the custom documents and
app-tagged instances, not arbitrary AWS-RunShellScript. IAM source JSON is a
template, not an automatic live policy update.

## Migrations and rollback

After deploy, the main-only migration job uses the same deployed digest/instance,
passes numbered SQL as data, and invokes the migration document. The backend
fetches the RDS secret in memory and connects using TLS verification. Advisory
locks/checksum ledger make repeated migrations safe; modifying an applied SQL
file is rejected. Transactional demo seeding runs once. `/ready` verifies schema
and DB connectivity before an immutable `deployed-v1.N` marker records success.
`/health` is independent of DB availability and supports ASG/bootstrap liveness.

Dispatch rollback on main with an explicit known-good version. After `dev`
approval it deploys the recorded digest, checks health and only then restores
`latest`. It does not downgrade the DB schema. Use additive migrations compatible
with the previous application release. A live rollback demonstration remains
separate from unit-test coverage.

## Dynamic README release status

After migration/readiness and known-good marking, the app workflow records its
version, source commit and digest in the GitHub Deployments API. Rollback records
the restored image's original commit, not the commit that ran the rollback
workflow. Workload teardown records `not deployed` and clears the source commit.
The README's Shields dynamic JSON badges read the latest record; caching may delay
the visual update. The history remains available in GitHub Deployments.

`scripts/publish-release-status.py` writes only to `daylight-dev-status`, a
**metadata-only environment**. No job runs in that environment and it has no
secrets; it does not replace protected `dev` or authorize an AWS deployment.
Only the already-protected final migration, rollback and workload teardown jobs
receive `deployments: write`. They pass GitHub's automatic token to this one step.
No PAT, repository-content write, bot commit or branch-protection bypass is used.
The public payload contains version/commit/digest/action/run link, not AWS keys,
passwords, account IDs or private ECR URLs. Failed build/deploy/migration attempts
and seed-image publication do not update it. A retry of the same record reuses it.

This records verified workflow outcomes, not live instance inspection. Changes
made outside the workflows are not automatically reflected. If publishing status
fails after successful delivery, the reporting step fails and the previous badge
can remain; the deployed app is not rolled back just because metadata failed.
During teardown, reporting failure produces a warning instead, so a GitHub
metadata outage cannot block deletion of the remaining ECR images/repository.

## Hosted destroy and encrypted plans

`apply_destroy` defaults to false. Workload and ECR plan jobs run first. Selecting
the checkbox also allows the workload apply, followed by ECR apply, each subject
to protected `dev` approval. The controller is hosted so it survives removal of
the private runner. The shared mutation lock covers the entire destroy workflow.
Finish active applies and cancel queued deliveries before teardown.

When apply is selected, `scripts/protect-plan.py` encrypts saved plans with GnuPG
AES-256 and integrity protection using `dev` Secret `TF_PLAN_PASSPHRASE`.
**Only `.tfplan.gpg` ciphertext is uploaded**, retained for one day. Approved
apply jobs decrypt into a temporary local file and apply the exact saved plan.
Wrong-key or modified ciphertext fails without publishing partial plaintext.
Never publish raw binary plans; sensitive state, including the CloudFront origin
header, remains readable inside an unencrypted saved plan.

```bash
gh workflow run destroy.yml --ref main
# Review both plans. This run also requires dev environment approvals.
gh workflow run destroy.yml --ref main -f apply_destroy=true
```

Workload teardown includes CloudFront, ALB, ASGs, RDS and application S3 buckets;
ECR cleanup removes all image versions and rollback history. The state bucket,
IAM/OIDC bootstrap and runner-token SecureString remain intentionally. Verify
empty managed workload/ECR states and account resources after final teardown.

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
These checks cover bootstrap, database access and data persistence. HTTPS was
verified in a later rollout; see [HTTPS evidence](https.md).
