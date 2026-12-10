#!/usr/bin/env bash
# One-time IAM setup by an administrator; the workflow never grants itself IAM access.
set -euo pipefail
ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
ROLE=ecr-bootstrap-dev
export AWS_PAGER=""
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
[[ "$ACCOUNT" == 432649419320 ]] || { echo 'Unexpected AWS account.' >&2; exit 1; }

if RESULT=$(aws iam get-role --role-name "$ROLE" 2>&1); then
  aws iam update-assume-role-policy --role-name "$ROLE" \
    --policy-document "file://$ROOT_DIR/docs/ecr-bootstrap/trust.json"
elif [[ "$RESULT" == *NoSuchEntity* ]]; then
  aws iam create-role --role-name "$ROLE" \
    --description 'GitHub main-only ECR bootstrap and initial image publishing' \
    --assume-role-policy-document "file://$ROOT_DIR/docs/ecr-bootstrap/trust.json" >/dev/null
else
  printf 'Cannot inspect bootstrap role:\n%s\n' "$RESULT" >&2
  exit 1
fi
aws iam put-role-policy --role-name "$ROLE" --policy-name ecr-bootstrap-dev \
  --policy-document "file://$ROOT_DIR/docs/ecr-bootstrap/permissions.json"
printf 'Ready: arn:aws:iam::%s:role/%s\n' "$ACCOUNT" "$ROLE"
