# Daylight · AWS dev environment

[![App CI](https://github.com/lisovska-a/dev_env_infra/actions/workflows/app.yml/badge.svg?branch=main)](https://github.com/lisovska-a/dev_env_infra/actions/workflows/app.yml)
[![Terraform CI](https://github.com/lisovska-a/dev_env_infra/actions/workflows/terraform.yml/badge.svg?branch=main)](https://github.com/lisovska-a/dev_env_infra/actions/workflows/terraform.yml)

A small daily, weekly and monthly planner with tasks and notes. Flask runs in a
Docker container on private EC2; PostgreSQL on RDS keeps the data. Terraform and
GitHub Actions provision, deploy, migrate, roll back and remove the environment.

**Shared demo:** there is no login or per-user isolation. Use mock data only;
every visitor can read, edit and delete the workspace.

## Release status

| Daylight dev | Last recorded value |
| --- | --- |
| Release | ![Dev release][release-badge] |
| Image source commit | ![Source commit][commit-badge] |

[Release history and verified image digests][release-history] · [Workflow runs][actions]

These badges read GitHub Deployments metadata. A successful app migration and
readiness check records the release; a successful rollback records the older
version it restored. Workload teardown records **not deployed**. An image push
alone does not update the release. Badge caches can take several minutes to
refresh. This is a record of completed workflow actions, not a live health probe;
manual changes outside the workflows are not detected.

The pipeline uses GitHub's automatic token with `deployments: write`. It does not
commit version changes to main or require a PAT for README updates.

## Architecture

```mermaid
flowchart LR
    Browser[Browser] -->|HTTPS| CDN[CloudFront]
    CDN -->|HTTP + origin header| ALB[Public ALB]
    ALB -->|HTTP 8000| App[Private EC2 · Flask in Docker]
    App -->|PostgreSQL TLS · 5432| DB[(Private RDS PostgreSQL)]
    App -->|Instance role| Secrets[Secrets Manager]
    GitHub[GitHub Actions] -->|OIDC| AWS[AWS deployment roles]
    Runner[Private EC2 runner] -->|SSM custom documents| App
    Runner --> ECR[Private ECR]
```

| Network tier | AZ A | AZ B | Routing |
| --- | --- | --- | --- |
| Web: ALB and NAT | `10.0.0.0/24` | `10.0.1.0/24` | Internet gateway |
| App and runner | `10.0.2.0/24` | `10.0.3.0/24` | Outbound through one NAT |
| Database | `10.0.4.0/24` | `10.0.5.0/24` | No internet/NAT default route |

- VPC `10.0.0.0/16`, two AZs, S3 gateway endpoint and optional ECR/SSM interface endpoints.
- App and runner ASGs: one desired / one maximum `t3.micro`, Ubuntu, encrypted EBS,
  IMDSv2, no public IP, SSH key, bastion or open port 22. Administration uses SSM.
- RDS: `db.t3.micro`, encrypted gp3 storage, Multi-AZ standby and seven-day backups
  by default. Only the app security group can connect on 5432.
- CloudFront provides trusted HTTPS without a purchased domain. Caching is
  disabled; ALB access requires CloudFront's origin prefix list and a secret
  header. **CloudFront → ALB is HTTP.** See [HTTPS design](docs/https.md).
- Private S3 buckets hold artifacts and access logs. RDS backups are native RDS
  snapshots, not files copied into these buckets.

## Repository map

```text
app/                         Flask app, browser UI, models, SQL migrations, Dockerfile
infra/bootstrap/ecr/         Separate Terraform root/state for ECR
infra/envs/dev/              Workload root: network, EC2/ASGs, ALB, RDS, SSM, CloudFront
infra/modules/              Reusable resource modules
infra/templates/            Minimal cloud-init and SSM document templates
.github/workflows/          Pre-setup, Terraform, app delivery, rollback, destroy
scripts/                    Bootstrap, build/promotion, SSM delivery and release helpers
docs/                       Configuration, IAM, workflow walkthrough and HTTPS details
```

## Deploy from zero

### 1. Prepare the one-time prerequisites

You need an AWS account, AWS CLI v2, Terraform **1.15.8** for CI parity, Python
**3.12**, Docker for local image work, and GitHub CLI for the commands below.
Install the Session Manager plugin if you want terminal SSM sessions.

1. Copy the safe example into an ignored local configuration file:

   ```bash
   mkdir -p .config
   cp config/dev.example.json .config/dev.json
   # Edit .config/dev.json with your own account, repository and resource names.
   eval "$(python3 scripts/configure-dev.py --file .config/dev.json --shell)"
   ```

2. Authenticate the bootstrap IAM identity and prepare the state bucket/local
   Terraform role. The caller needs the documented bootstrap permissions:

   ```bash
   aws login --profile bootstrap
   AWS_PROFILE=bootstrap bash scripts/bootstrap.sh
   ```

   Follow the script's profile instructions, then rerun if initialization stopped
   for missing profiles. It creates/reuses the state bucket and local deploy role
   and runs `terraform init`; it does not plan or apply workload infrastructure.

3. Configure the OIDC provider, CI roles and scoped supplemental IAM policies using
   [manual IAM setup](docs/manual-oidc/README.md) and [ECR bootstrap setup](docs/ecr-bootstrap/README.md).
   Policy JSON files are templates; render them with `python3 scripts/render-policies.py`.
4. Set the [GitHub configuration](docs/github-dev-configuration.md): non-secret
   Variables in `dev` and `dev-config`, protected `dev` approvals/main-only branches,
   and `TF_PLAN_PASSPHRASE` as a strong `dev` Secret for encrypted destroy plans.
   Store the runner registration PAT in SSM Parameter Store **SecureString**, not
   Git or user-data. AWS credentials come from OIDC and instance profiles.

These prerequisites survive normal teardown. Pre-setup is not an account/IAM
bootstrap workflow and cannot recreate missing state-bucket credentials or roles.

### 2. Run the workflows in order

Run from the repository root and wait for each workflow to finish before starting
the next. Approve protected jobs through **Review deployments → dev**.

```bash
# ECR + scanned seed image + private runner/network/storage.
gh workflow run ecr-bootstrap.yml --ref main

# After pre-setup succeeds: remaining infrastructure and SSM documents.
gh workflow run terraform.yml --ref main

# After Terraform succeeds: app release, migration/seed and readiness checks.
gh workflow run app.yml --ref main
```

The bootstrap runner target uses the same workload state as the full Terraform
root. ECR has its own state. Never import a resource into both states; see the
[ECR state handoff](docs/ecr-bootstrap/README.md#state-ownership-and-cleanup) for older setups.

### 3. Open and verify the app

Open the HTTPS URL in the workflow's environment/summary. With the workload
backend initialized locally, you can also retrieve it directly:

```bash
APP_URL=$(terraform -chdir=infra/envs/dev output -raw app_url)
curl --fail "$APP_URL/health"   # Process liveness, independent of RDS.
curl --fail "$APP_URL/ready"    # RDS connectivity and application schema.
```

Use the CloudFront HTTPS URL. Direct access to ALB DNS is intentionally restricted.

## Daily development and delivery

1. Create a short-lived `feature/*` branch, make changes and open a PR to main.
2. PRs run app tests, dependency auditing, a hosted image build/scan and Terraform
   validation. Trusted same-repository feature PRs also get a read-only TF plan.
3. Merge when **App checks** and **Terraform checks** pass and conversations are
   resolved. The sole owner can merge their own PR; no second reviewer is required.
4. Main changes trigger the relevant workflow. Approve apply/deploy/migration jobs
   in `dev` after reviewing the plan and scan results. Manual dispatch is also available.

App-path feature pushes run hosted build/test without publishing. Outside
contributors require workflow-run approval; inspect workflow changes before
approving them. Main app builds and apply/deploy jobs use the private worker.
Infrastructure and app pipelines share a mutation lock, but it does not guarantee
which pipeline runs first when both are triggered together.

**Image flow:** build once → scan that archive → promote the same image to ECR →
deploy its immutable digest through a custom SSM document. Images receive a short
commit tag, sequential `v1.N` release tag and mutable `latest`; this is not full
semantic-version calculation from commit messages. A successful migration and
`/ready` check adds the immutable `deployed-v1.N` known-good marker and updates the
release record behind the README badges.

**Migrations:** numbered SQL files have a checksum ledger and advisory locks.
Repeated runs skip applied migrations; editing an already-applied migration is
rejected. Demo seeding runs once. Write additive migrations compatible with the
previous app version so rollback remains possible.

See the [workflow walkthrough](docs/terraform-workflow.md) for job, permission,
artifact, state-locking and SSM details.

## Local app and tests

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r app/requirements.txt
python app/app.py
# Open http://127.0.0.1:5000
```

Local mode uses an ignored SQLite database under `app/instance/` and seeded demo
data. Production uses RDS and reads its managed password from Secrets Manager at
runtime; it never silently falls back to SQLite.

```bash
python -m unittest discover -s app -p 'test_*.py' -v
python -m unittest discover -s scripts/tests -p 'test_*.py' -v
```

PostgreSQL integration tests require a disposable `TEST_DATABASE_URL` whose database
name ends in `_test`; otherwise those tests are skipped locally. CI supplies its
own disposable PostgreSQL service. GnuPG is required for the plan-encryption tests.
Never point test commands at RDS.

## Roll back a release

Choose a version with a `deployed-v1.N` marker, then run and approve:

```bash
gh workflow run rollback.yml --ref main -f version=v1.2
```

The workflow deploys that existing digest, checks health and then restores
`latest`. It records the restored version in the README badges. It does not
rebuild the image, run Terraform or downgrade the database schema. Releases
without a known-good marker are rejected.

## Tear down

Finish active deliveries and cancel queued release runs first, so they cannot
recreate resources after teardown. Preview before selecting deletion:

```bash
# Preview workload and ECR destroy plans; applies are skipped.
gh workflow run destroy.yml --ref main

# Delete workloads, then ECR and all its images. Protected approvals still apply.
gh workflow run destroy.yml --ref main -f apply_destroy=true
```

The hosted controller survives removal of the private worker. It encrypts saved
plans before artifact upload and applies the exact decrypted plans. Successful
workload teardown changes the release record to **not deployed**.

Deletion includes the app/runner, RDS, network, ALB, CloudFront, artifact/log buckets
and ECR images. Dev defaults permit deleting bucket contents/images and skip the
final RDS snapshot: **workspace data and rollback history are lost**. Preserve
backups first if you need the data. The state bucket, IAM/OIDC bootstrap, GitHub
configuration and runner-token SecureString remain. Verify the two Terraform
states have no managed resources after cleanup. NAT, RDS, ALB, EC2 and interface
endpoints incur charges while provisioned; destroy disposable environments when idle.

## Security boundaries and remaining work

- AWS write trust requires the exact immutable repository identity, main ref and
  `dev` context. State is private S3 with native lockfiles; no state or raw plans
  belong in Git/public artifacts.
- Main requires PRs/checks and blocks force pushes/deletion, including for admins.
  `dev` requires owner approval and disallows approval bypass. Secret scanning
  and push protection are enabled. Version reporting gets only GitHub deployment
  write permission, not repository-content write permission.
- The persistent runner has Docker and AWS instance-role permissions. Hosted PR
  builds and outside-run approval reduce exposure; reviewing outside workflow
  changes is still necessary.
- The backend explicitly denies all Parameter Store value reads, including
  history and recursive paths, while retaining SSM management and access to its
  exact RDS Secrets Manager secret. Runner-token reads belong to the runner role.
- The app is a shared unauthenticated demo and currently uses the RDS master
  credential. Authentication and a separate minimally privileged app DB user are
  further hardening tasks. CloudFront-origin traffic is HTTP, not end-to-end TLS.
- Finish the live known-good rollback demonstration and a final full recreation /
  cleanup cycle with the latest configuration before claiming complete L2 proof.

[release-history]: https://github.com/lisovska-a/dev_env_infra/deployments/activity_log?environments_filter=daylight-dev-status
[actions]: https://github.com/lisovska-a/dev_env_infra/actions
[release-badge]: https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fapi.github.com%2Frepos%2Flisovska-a%2Fdev_env_infra%2Fdeployments%3Fenvironment%3Ddaylight-dev-status%26per_page%3D1&query=%24%5B0%5D.payload.version&label=dev+release&color=70856b&cacheSeconds=300
[commit-badge]: https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fapi.github.com%2Frepos%2Flisovska-a%2Fdev_env_infra%2Fdeployments%3Fenvironment%3Ddaylight-dev-status%26per_page%3D1&query=%24%5B0%5D.payload.commit_short&label=source&color=70856b&cacheSeconds=300
