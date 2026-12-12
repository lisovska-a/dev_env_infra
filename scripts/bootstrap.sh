#!/usr/bin/env bash
set -euo pipefail

# Run with BootstrapUser's temporary credentials. Plan and apply stay manual.

# BootstrapUser → create bucket, role, and policies
# terraform-dev → assume role and verify identity
# terraform-dev → initialize Terraform’s remote backend

PROFILE="${AWS_PROFILE:-bootstrap}"
REGION="${AWS_REGION:-${AWS_DEFAULT_REGION:-}}"
ACCOUNT_ID="${AWS_ACCOUNT_ID:?Load dev configuration first}"
BUCKET="${TF_STATE_BUCKET:?Load dev configuration first}"
ROLE="${TF_LOCAL_ROLE_NAME:?Set TF_LOCAL_ROLE_NAME for local bootstrap}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

command -v aws >/dev/null || { echo "Install AWS CLI v2 first." >&2; exit 1; }
command -v terraform >/dev/null || { echo "Install Terraform >= 1.10 first." >&2; exit 1; }
if [[ -z "$REGION" ]]; then
  REGION="$(aws configure get region --profile "$PROFILE" || true)"
fi
[[ -n "$REGION" ]] || { echo "Set AWS_REGION to your chosen AWS region." >&2; exit 1; }
export AWS_PAGER=""

aws_cli() {
  aws --profile "$PROFILE" --region "$REGION" "$@"
}

CALLER="$(aws_cli sts get-caller-identity --query Arn --output text)"
if [[ "$CALLER" != "${BOOTSTRAP_PRINCIPAL_ARN:?Set BOOTSTRAP_PRINCIPAL_ARN}" ]]; then
  echo "Expected BootstrapUser in account $ACCOUNT_ID; got $CALLER." >&2
  exit 1
fi
echo "Bootstrapping as $CALLER in $REGION"
python3 "$SCRIPT_DIR/render-policies.py"
POLICY_DIR="$SCRIPT_DIR/../.build/policies/scripts/policies"

if BUCKET_CHECK="$(aws_cli s3api head-bucket --bucket "$BUCKET" \
  --expected-bucket-owner "$ACCOUNT_ID" 2>&1)"; then
  echo "Using existing bucket: $BUCKET"
elif [[ "$BUCKET_CHECK" == *"(404)"* ]]; then
  CREATE_ARGS=(--bucket "$BUCKET")
  if [[ "$REGION" != "us-east-1" ]]; then
    CREATE_ARGS+=(--create-bucket-configuration "LocationConstraint=$REGION")
  fi
  aws_cli s3api create-bucket "${CREATE_ARGS[@]}" >/dev/null
else
  printf 'Cannot access the bucket; check its owner and your permissions:\n%s\n' "$BUCKET_CHECK" >&2
  exit 1
fi

BUCKET_REGION="$(aws_cli s3api get-bucket-location --bucket "$BUCKET" \
  --expected-bucket-owner "$ACCOUNT_ID" --query LocationConstraint --output text)"
case "$BUCKET_REGION" in
  None) BUCKET_REGION="us-east-1" ;;
  EU) BUCKET_REGION="eu-west-1" ;;
esac
if [[ "$BUCKET_REGION" != "$REGION" ]]; then
  echo "Bucket is in $BUCKET_REGION; rerun with AWS_REGION=$BUCKET_REGION." >&2
  exit 1
fi

aws_cli s3api put-public-access-block --bucket "$BUCKET" \
  --expected-bucket-owner "$ACCOUNT_ID" \
  --public-access-block-configuration \
  'BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true'
aws_cli s3api put-bucket-ownership-controls --bucket "$BUCKET" \
  --expected-bucket-owner "$ACCOUNT_ID" \
  --ownership-controls 'Rules=[{ObjectOwnership=BucketOwnerEnforced}]'
aws_cli s3api put-bucket-versioning --bucket "$BUCKET" \
  --expected-bucket-owner "$ACCOUNT_ID" --versioning-configuration Status=Enabled
aws_cli s3api put-bucket-encryption --bucket "$BUCKET" \
  --expected-bucket-owner "$ACCOUNT_ID" \
  --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
aws_cli s3api put-bucket-policy --bucket "$BUCKET" \
  --expected-bucket-owner "$ACCOUNT_ID" \
  --policy "file://$POLICY_DIR/state-bucket.json"

if ROLE_CHECK="$(aws_cli iam get-role --role-name "$ROLE" 2>&1)"; then
  echo "Updating existing role trust: $ROLE"
  aws_cli iam update-assume-role-policy --role-name "$ROLE" \
    --policy-document "file://$POLICY_DIR/terraform-trust.json"
elif [[ "$ROLE_CHECK" == *"(NoSuchEntity)"* ]]; then
  aws_cli iam create-role --role-name "$ROLE" \
    --description "Terraform deployment role for dev" \
    --assume-role-policy-document "file://$POLICY_DIR/terraform-trust.json" >/dev/null
else
  printf 'Cannot inspect the deployment role:\n%s\n' "$ROLE_CHECK" >&2
  exit 1
fi
aws_cli iam put-role-policy --role-name "$ROLE" --policy-name terraform-state-dev \
  --policy-document "file://$POLICY_DIR/terraform-state.json"
aws_cli iam put-role-policy --role-name "$ROLE" --policy-name terraform-infra-dev \
  --policy-document "file://$POLICY_DIR/terraform-infra.json"

cat <<EOF

AWS bootstrap resources are ready. Terraform initialization follows profile verification.
State bucket: s3://$BUCKET
State key:    $TF_STATE_KEY
Role:         arn:aws:iam::$ACCOUNT_ID:role/$ROLE

Add these profiles to ~/.aws/config yourself (merge with existing entries):

[profile bootstrap-process-dev]
credential_process = aws configure export-credentials --profile $PROFILE --format process
region = $REGION

[profile terraform-dev]
role_arn = arn:aws:iam::$ACCOUNT_ID:role/$ROLE
source_profile = bootstrap-process-dev
region = $REGION

Verify role assumption (IAM changes can take a short time to propagate):
  aws sts get-caller-identity --profile terraform-dev

The role has state/lockfile access and the L1 infrastructure permissions.
Use descriptive names ending in -dev, such as app-dev and postgres-dev.
Storage buckets: $ARTIFACTS_BUCKET_NAME and $ACCESS_LOGS_BUCKET_NAME.
EOF

if ! ROLE_IDENTITY="$(aws --profile terraform-dev --region "$REGION" \
  sts get-caller-identity --query Arn --output text)"; then
  echo "Add the profiles shown above and rerun the script. If already configured, check your login and allow time for IAM changes to propagate." >&2
  exit 1
fi
if [[ "$ROLE_IDENTITY" != "arn:aws:sts::${ACCOUNT_ID}:assumed-role/${ROLE}/"* ]]; then
  echo "Expected $ROLE; terraform-dev resolved to $ROLE_IDENTITY. Initialization stopped." >&2
  exit 1
fi

echo "Initializing Terraform as $ROLE_IDENTITY"
AWS_PROFILE=terraform-dev terraform -chdir="$SCRIPT_DIR/../infra/envs/dev" init \
  -input=false \
  -backend-config="bucket=$BUCKET" \
  -backend-config="key=$TF_STATE_KEY" \
  -backend-config="region=$REGION" \
  -backend-config="profile=terraform-dev" \
  -backend-config="use_lockfile=true"

echo "Bootstrap and remote backend initialization complete. Plan and apply remain manual."
echo "For subsequent Terraform commands: export AWS_PROFILE=terraform-dev"
