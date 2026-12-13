# HTTPS without a purchased domain

The workload Terraform root creates a CloudFront distribution with the AWS-issued
`https://<distribution>.cloudfront.net` hostname and certificate. No Route 53 zone,
domain purchase or ACM certificate is needed. `terraform output -raw app_url`
returns this URL. The infrastructure workflow publishes and checks it after apply.

Traffic follows browser **HTTPS → CloudFront → HTTP ALB → HTTP container**.
TLS terminates at CloudFront; this is not end-to-end TLS. A domain and origin
certificate, or a separate private-origin design, are needed to change that.
The CloudFront default certificate uses AWS's default-domain TLS security policy.

HTTP requests to CloudFront redirect to HTTPS. Caching is disabled for the whole
website, including its API and readiness checks. All HTTP methods, viewer headers
(including both Host and Origin), cookies and query strings reach the backend so
task/note CRUD and same-origin validation continue to work. Managed security
response headers are added without removing the app's content security policy.
Transient 5xx responses are not cached.

The ALB security group accepts port 80 only from the AWS-managed CloudFront
origin-facing prefix list. Its listener forwards only requests bearing a random
origin header generated once by Terraform. Other requests receive 403 if they
can reach the listener. The former ALB URL is no longer a public app entry point.
Target-group health probes go directly to the instance and need no origin header.
The header is sensitive in plans, but remains in remote state and AWS API resource
configuration; access to those resources must remain restricted.

## IAM and rollout

Render the policy templates using the existing local configuration:

```bash
eval "$(python3 scripts/configure-dev.py --file .config/dev.json --shell)"
python3 scripts/render-policies.py
```

Using an IAM administrator, create customer-managed policy
`cloudfront-management-dev` from the rendered
`.build/policies/docs/manual-oidc/cloudfront-management.json` and attach it to
`terraform-ci-apply-dev` and the human `terraform-deploy-dev` role. This keeps
within their combined inline-policy limit. Add the rendered
`cloudfront-read-permissions.json` to `terraform-plan-dev` as an inline policy
named `cloudfront-read-dev`. Management is restricted to this project's dev tags;
the plan role only gets discovery/read permissions. No OIDC trust changes are needed.

Run **Terraform dev** first and wait for CloudFront's global deployment and its
HTTPS health check to finish. Then run **App dev**. Keep the infrastructure and
app-workflow changes in separate commits during the first rollout, and avoid
starting app delivery/rollback until the CDN exists. Update the Terraform lock file for the new `hashicorp/random` provider
on macOS and Linux before pushing. No new GitHub variable or secret is required:
app delivery, migration readiness and rollback discover the deployed distribution
by its ALB origin using `scripts/app_url.py`, without reading Terraform state.

The distribution belongs to workload state, so **Destroy dev infrastructure**
also disables and deletes it. CloudFront deployment/deletion can add several
minutes. `retain_on_delete` is not enabled. The scoped management policy includes
update/delete for that cleanup. The hosted runner pre-setup target does not
create CloudFront; the normal full infrastructure apply does.

The distribution uses pay-as-you-go billing and `PriceClass_100`; it does not
purchase a domain, reserved capacity, WAF or a paid flat-rate plan. AWS usage
charges and account-specific free allowances still apply.

## Live verification — 13 December 2026

The [infrastructure rollout](https://github.com/lisovska-a/dev_env_infra/actions/runs/49089566056)
completed successfully. Live checks verified a trusted certificate with TLS 1.3,
HTTP-to-HTTPS 301 redirection, the page and its static assets, RDS readiness, and
note create/edit/read/delete through the HTTPS endpoint without stale API data.
Cross-origin writes returned 403. The temporary test note was removed, and the
ALB's only ingress rule referenced the CloudFront managed prefix list.

References: [CloudFront-provided HTTPS certificate](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/using-https-viewers-to-cloudfront.html),
[restricting ALB access](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/restrict-access-to-load-balancer.html),
[CloudFront pricing](https://aws.amazon.com/cloudfront/pricing/).
