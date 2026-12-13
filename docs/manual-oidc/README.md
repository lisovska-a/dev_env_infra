> **Deployment configuration:** load the `dev` settings as described in [../github-dev-configuration.md](../github-dev-configuration.md) before using these commands. IAM JSON sources are templates: render them into `.build/policies/` before pasting or applying. No account-specific `.tfvars` is committed.

The hardened configuration uses a custom OIDC subject containing immutable repo
identity, ref and context. Write roles require **main + environment dev**; the
GitHub environment requires owner approval and main-only deployments. The source
JSON files are templates; render them before applying.

# Create the CI roles manually in AWS IAM

Use an IAM administrator in account `${AWS_ACCOUNT_ID}`. The roles and OIDC provider
are intentionally outside Terraform. Do not attach these policies to the EC2
runner's instance role or replace the human `terraform-deploy-dev` role.

The existing provider must be
`arn:aws:iam::${AWS_ACCOUNT_ID}:oidc-provider/token.actions.githubusercontent.com`,
with audience `sts.amazonaws.com`. The repository's verified subject prefix is
`${OIDC_SUBJECT_PREFIX}`.

## 1. Read-only plan role

1. Open **IAM → Roles → Create role → Custom trust policy**.
2. Paste [plan-trust.json](plan-trust.json).
3. Skip managed permission policies.
4. Name the role **terraform-plan-dev**, using the default `/` path, and create it.
   Add the rendered `plan-read-permissions.json` as inline policy
   **terraform-plan-read-dev**. This matches the live role's infrastructure reads,
   scoped ECR discovery (including `DescribeImages`), state/configuration reads,
   and access to our three SSM documents/tagged bootstrap association.
5. Open the role → **Permissions → Add permissions → Create inline policy → JSON**.
   Paste [plan-guardrails.json](plan-guardrails.json), and name it
   **plan-guardrails-dev**.

The trust permits this repository's PR subject and its main branch subject.
The read policy allows resource discovery and state reads; the additional explicit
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

## 3. Deployment environment

Protect `dev` with the owner as required reviewer, main-only selected deployment
branches (no tags), and administrator approval bypass disabled. Self-review is
allowed for deployment approvals because the owner is the sole operator.
Read-only configuration jobs use separate `dev-config`, with the same non-secret
Variables and no Secrets/approval gate.

AWS trusts must enforce the main ref as well as the `dev` context. An environment
subject alone does not prove the branch. Adding `environment: dev` to YAML alone
does not configure any approval rule.

## Application command documents

`app-deploy-permissions.json` is the replacement `app-deploy-dev` inline policy:
it permits only our `app-deploy-dev` and `app-migrate-dev` documents and app-tagged
instances. The documents themselves are managed by the workload Terraform root.
Attach `ssm-document-management.json` as a separate **customer-managed policy**
to the CI and human Terraform deployment roles for document create/read/update/
delete/tag operations and the tag-scoped bootstrap State Manager association.
It manages `SSM_BOOTSTRAP_DOCUMENT`, `SSM_DEPLOY_DOCUMENT`, and
`SSM_MIGRATE_DOCUMENT`; it grants association creation only with the project/dev/name
tags and lifecycle access to associations bearing those tags. It does not grant
generic `SendCommand`. Do not add it as another inline policy: the human role's
existing inline policies are close to the combined size limit. Neither JSON
contains secret values. See the
[first rollout instructions](../terraform-workflow.md#first-rollout-of-the-documents)
before updating callers; the live IAM policies are not changed by editing JSON.

## HTTPS permissions

For the HTTPS entry point, add `cloudfront-read-permissions.json` to the plan role
and attach customer-managed `cloudfront-management-dev` to both deployment roles.
See [HTTPS rollout](../https.md#iam-and-rollout). These are separate from the
near-limit infrastructure inline policies; they do not modify OIDC trusts.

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

## Main-only OIDC and repository protections

`github-subject.json` includes `repo`, `ref`, and `context`. With the verified
immutable prefix, both the apply and ECR roles accept only:
`${OIDC_SUBJECT_PREFIX}:ref:refs/heads/main:environment:dev`.
The plan role accepts main without an environment
(`...:ref:refs/heads/main:ref:refs/heads/main`) and PR merge refs with
`:pull_request` context. It remains read-only; state access is for trusted
contributors only, not arbitrary fork code.

Disable Actions and finish active jobs before a coordinated subject change.
Update **all three** AWS trust policies, then apply GitHub's subject configuration.
Use an IAM administrator or the authorized human deployment role, never CI itself:

```bash
aws iam update-assume-role-policy --profile terraform-dev \
  --role-name terraform-plan-dev \
  --policy-document file://.build/policies/docs/manual-oidc/plan-trust.json &&
aws iam update-assume-role-policy --profile terraform-dev \
  --role-name terraform-ci-apply-dev \
  --policy-document file://.build/policies/docs/manual-oidc/apply-trust.json &&
aws iam update-assume-role-policy --profile terraform-dev \
  --role-name ecr-bootstrap-dev \
  --policy-document file://.build/policies/docs/ecr-bootstrap/trust.json &&
gh api --method PUT repos/${REPOSITORY}/actions/oidc/customization/sub \
  --input docs/manual-oidc/github-subject.json
```

Do not change GitHub's subject if an AWS update fails. The narrower setup
permission template covers the three exact role ARNs. The CI apply role cannot
update its own trust or these other CI identities.

After the repository is public, apply `main-protection.json`. It requires a PR,
`App checks` and `Terraform checks` from GitHub Actions, current-base checks,
resolved conversations, no force pushes/deletion, and includes administrators.
There are **zero required approvals from another person**, by the sole owner's
choice. GitHub cannot accept a self-approval on a PR; passing required checks lets
the owner merge their own PR instead. Do not claim independent PR review is
configured. Deployment approvals are separate and still required in `dev`.

Require approval of **all outside collaborators' workflow runs**, including return
contributors. Keep PR execution on hosted workers, review modified workflow files
before approval, and never enable write tokens or secrets for fork PRs. Enable
secret scanning and push protection. Do not expose saved binary plans publicly;
the destroy workflow publishes only encrypted plans and uses a `dev` Secret.

Run Terraform dev on main to verify read-only OIDC, plan, and the approval gate.
Do not approve apply unless its plan is acceptable. A feature/PR/tag token cannot
match the write-role subject; environment branch rules provide another check.
