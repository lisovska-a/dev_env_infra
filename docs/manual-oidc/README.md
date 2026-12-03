# Create the CI roles manually in AWS IAM

Use an IAM administrator in account `432649419320`. The roles and OIDC provider
are intentionally outside Terraform. Do not attach these policies to the EC2
runner's instance role or replace the human `terraform-deploy-dev` role.

The existing provider must be
`arn:aws:iam::432649419320:oidc-provider/token.actions.githubusercontent.com`,
with audience `sts.amazonaws.com`. The repository's verified subject prefix is
`repo:lisovska-a@209936585/dev_env_infra@1440206898`.

## 1. Read-only plan role

1. Open **IAM → Roles → Create role → Custom trust policy**.
2. Paste [plan-trust.json](plan-trust.json).
3. On the permissions page attach AWS-managed **ReadOnlyAccess** (not an
   administrator policy).
4. Name the role **terraform-plan-dev**, using the default `/` path, and create it.
5. Open the role → **Permissions → Add permissions → Create inline policy → JSON**.
   Paste [plan-guardrails.json](plan-guardrails.json), and name it
   **plan-guardrails-dev**.

The trust permits this repository's PR subject and its main branch subject.
ReadOnlyAccess allows resource discovery and state reads; the additional explicit
Deny prevents fetching SSM/Secrets Manager secret values or downloading other S3
objects. State remains sensitive and is exposed only to trusted contributors.
The default PR subject cannot distinguish feature branches or fork origins;
the workflow filters same-repository `feature/*` PRs, and GitHub fork-token
permissions must remain restricted. Never enable sending write tokens to fork PRs.
Plans use `-lock=false`, so the role needs no state-lock write permission.

## 2. Apply role

1. **IAM → Roles → Create role → Custom trust policy**.
2. Paste [apply-trust.json](apply-trust.json).
3. Skip managed permission policies. Do not attach ReadOnlyAccess or AdministratorAccess.
4. Name the role **terraform-ci-apply-dev**, using the default `/` path, and create it.
5. **Permissions → Add permissions → Create inline policy → JSON**.
   Paste [apply-permissions.json](apply-permissions.json) and name it
   **terraform-ci-apply-dev**.
6. On the role's details page set **Maximum session duration → 2 hours**. The
   workflow requests 7,200 seconds; leaving the one-hour default would fail STS.

The permissions combine the existing workload infrastructure policy, dev state
and lockfile access, and an explicit deny protecting both CI roles and the OIDC
provider from modification by this deployment role. The human deploy role remains
protected by the existing infrastructure-policy deny too.

Use an **inline role policy**, not a customer-managed policy: this document fits
the 10,240-character combined role-inline limit, but exceeds the 6,144-character
customer-managed-policy limit. Optional Sid labels were removed; permissions were
copied without widening their allows. Do not attach duplicate policies from older
setup attempts. This is a manual snapshot of `scripts/policies/terraform-infra.json`
and `terraform-state.json`; review/update it manually when workload permissions
change, keeping the CI identity protection statement and checking the size limit.

## 3. Protect the GitHub environment before running apply

In **GitHub → repository Settings → Environments → dev**:

- Configure required reviewers (verify this is supported by your repository plan).
- Allow deployments from the selected **branch `main` only**, with no tags.
- Disable approval bypass where available; prevent self-review if another reviewer
  is available.

The apply trust uses the `:environment:dev` subject. Environment subjects do not
include a branch, so the main-only environment rule is required to enforce the
branch restriction. Adding the YAML alone does not create an approval gate.

The workflow already references these exact role ARNs; no workflow change is needed.
The manually-managed IAM roles do not need access to any bootstrap state path.
The regular state remains `dev/terraform.tfstate` in the existing S3 bucket.

## Removed bootstrap and cleanup

The Terraform root for CI roles, its extra backend configuration, temporary IAM
bootstrap-policy file and shell bootstrap script have been removed from this repo.
No AWS resources or remote state objects were deleted by that local cleanup.

If a prior successful role-bootstrap apply did create managed resources, retain
its remote state backup and stop using that configuration; do not run its destroy
against roles you intend to keep. Previous lock failures alone did not create roles.
Any temporary GitHubOidcBootstrap policy already attached to BootstrapUser can be
detached once manual setup is complete. No broad state access is needed for this
manual process.

To retire the setup, finish workload teardown first, then manually remove the CI
roles' inline policies/attachments and delete the roles. Delete the OIDC provider
only if no other workflow uses it.

Reference: [GitHub OIDC with AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws).
