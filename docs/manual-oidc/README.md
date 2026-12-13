> **Deployment configuration:** load the `dev` settings as described in [../github-dev-configuration.md](../github-dev-configuration.md) before using these commands. IAM JSON sources are templates: render them into `.build/policies/` before pasting or applying. No account-specific `.tfvars` is committed.

> **Current status:** GitHub protection rules are deferred by user choice. The
> stricter trust JSONs and custom-subject configuration below are prepared but
> have **not** been applied in AWS/GitHub. Live CI still uses the earlier
> environment-based write trust. Apply the coordinated commands in “Main-only
> OIDC and repository protections” before treating those JSONs as the live setup.
> Branch-protection commands are optional reference, not a completed task.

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

## 3. Earlier environment-based trust (live setup; protections deferred)

In **GitHub → repository Settings → Environments → dev**:

- Configure required reviewers (verify this is supported by your repository plan).
- Allow deployments from the selected **branch `main` only**, with no tags.
- Disable approval bypass where available; prevent self-review if another reviewer
  is available.

The live apply trust currently uses the `:environment:dev` subject; the prepared
replacement JSON uses an explicit main ref. Environment subjects do not
include a branch, so the main-only environment rule is required to enforce the
branch restriction. Adding the YAML alone does not create an approval gate.

The workflow already references these exact role ARNs; no workflow change is needed.
The manually-managed IAM roles do not need access to any bootstrap state path.
The regular state remains `${TF_STATE_KEY}` in the existing S3 bucket.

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

The hardened trust JSONs use a customized subject containing `repo` and `ref`.
The immutable repository IDs remain included. The write role accepts only
`${OIDC_SUBJECT_PREFIX}:ref:refs/heads/main`.
The plan role accepts main and PR merge refs, with read-only permissions.
Workflow filters additionally restrict PR plans to same-repository feature branches.
An environment name alone is no longer used as proof of the branch.

Apply the AWS trusts **before** changing the GitHub subject. Do not change the
GitHub setting if either AWS command fails; it would break the existing jobs.
An administrator can temporarily attach `trust-update-permissions.json` to
BootstrapUser to permit only these two role trust updates. Remove that temporary
policy afterward. The currently connected bootstrap identity was denied this
operation, so the live policies have not yet changed.

```bash
aws iam update-assume-role-policy --profile bootstrap \
  --role-name terraform-plan-dev \
  --policy-document file://.build/policies/docs/manual-oidc/plan-trust.json &&
aws iam update-assume-role-policy --profile bootstrap \
  --role-name terraform-ci-apply-dev \
  --policy-document file://.build/policies/docs/manual-oidc/apply-trust.json &&
gh api --method PUT repos/${REPOSITORY}/actions/oidc/customization/sub \
  --input docs/manual-oidc/github-subject.json
```

After GitHub Pro is enabled for this private personal repository, apply:

```bash
gh api --method PUT repos/${REPOSITORY}/branches/main/protection \
  --input docs/manual-oidc/main-protection.json
```

This requires PRs, one approval from another eligible reviewer, passing app and
Terraform checks on the current base, resolved conversations, and protects main
from force pushes/deletion. Administrators are included. Ensure a second reviewer
is available: authors cannot approve their own PR. PR workflows run on all paths
so required checks will not remain pending on documentation-only changes. Push
workflows retain path filters to keep infrastructure/app delivery independent.
Merge the workflow changes before enabling the required checks.

GitHub Pro supports private branch protections, but native required reviewers
for private deployment environments require GitHub Enterprise. Upgrading to Pro
alone does not turn the current `dev` environment into a manual deployment gate.
Choose an Enterprise environment gate or implement a separate manual-dispatch
release approval flow before claiming the capstone approval requirement is met.

Verify main OIDC success and PR read-only OIDC success after applying. Also test
that a feature ref cannot assume the write role. Do not enable AWS write trust
for wildcard refs to fix an authentication error.
