#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PROFILE="${AWS_PROFILE:-terraform-dev}"
export AWS_PROFILE="$PROFILE" AWS_PAGER=""

for tool in aws docker git; do
  command -v "$tool" >/dev/null || { echo "Missing command: $tool" >&2; exit 1; }
done
docker info >/dev/null
docker buildx version >/dev/null

COMMIT="$(git -C "$ROOT_DIR" rev-parse --short=12 HEAD)"
TAG="${1:-$COMMIT-$(date -u +%Y%m%d%H%M%S)}"
[[ "$TAG" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}$ ]] || {
  echo "Invalid image tag: $TAG" >&2; exit 1;
}
mkdir -p "$ROOT_DIR/.build"
LOG_FILE="$ROOT_DIR/.build/publish-$TAG.log"
exec > >(tee "$LOG_FILE") 2>&1
trap 'echo "Publish failed. See $LOG_FILE" >&2' ERR

# ECR has its own bootstrap state; no workload Terraform init is required.
REGION="${AWS_REGION:?Load dev configuration first}"
REPOSITORY_NAME="${ECR_REPOSITORY_NAME:?Load dev configuration first}"
REPOSITORY_URL="$(aws --profile "$PROFILE" --region "$REGION" ecr describe-repositories \
  --repository-names "$REPOSITORY_NAME" --query 'repositories[0].repositoryUri' --output text)"
REGISTRY="${REPOSITORY_URL%%/*}"
REPOSITORY_NAME="${REPOSITORY_URL#*/}"
if [[ "$REGISTRY" != "${AWS_ACCOUNT_ID:?Load dev configuration first}.dkr.ecr.${REGION}.amazonaws.com" ]]; then
  echo "Unexpected registry: $REGISTRY" >&2
  exit 1
fi

echo "Publishing $REPOSITORY_URL:$TAG for linux/amd64"
aws --profile "$PROFILE" --region "$REGION" sts get-caller-identity
aws --profile "$PROFILE" --region "$REGION" ecr get-login-password \
  | docker login --username AWS --password-stdin "$REGISTRY"
IMAGE_TAGS=(--tag "$REPOSITORY_URL:latest")
if [[ "$TAG" != "latest" ]]; then
  IMAGE_TAGS+=(--tag "$REPOSITORY_URL:$TAG")
fi
docker buildx build --platform linux/amd64 --provenance=false --progress plain \
  --label "org.opencontainers.image.revision=$COMMIT" \
  "${IMAGE_TAGS[@]}" --push "$ROOT_DIR/app"

DIGEST="$(aws --profile "$PROFILE" --region "$REGION" ecr describe-images \
  --repository-name "$REPOSITORY_NAME" --image-ids "imageTag=$TAG" \
  --query 'imageDetails[0].imageDigest' --output text)"
[[ "$DIGEST" =~ ^sha256:[a-f0-9]{64}$ ]] || { echo "Invalid image digest: $DIGEST" >&2; exit 1; }
IMAGE_URI="$REPOSITORY_URL:latest"
printf '%s\n' "$IMAGE_URI" > "$ROOT_DIR/.build/image-uri.txt"
printf '%s\n' "$IMAGE_URI" > "$ROOT_DIR/.build/image-uri-$TAG.txt"
printf '\nPublish succeeded.\nBuild tag: %s\nDeployment image: %s\nPublished digest: %s\nSaved URI: %s\nLog: %s\n' \
  "$TAG" "$IMAGE_URI" "$DIGEST" "$ROOT_DIR/.build/image-uri.txt" "$LOG_FILE"
