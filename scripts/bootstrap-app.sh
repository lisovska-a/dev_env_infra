#!/bin/bash
# Executed as root by our Terraform-managed State Manager command document.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
: "${AWS_DEFAULT_REGION:?Missing region}" "${APP_REPOSITORY_URL:?Missing ECR repository}"

cloud-init status --wait
# Serialize bootstrap, association re-runs and normal SSM deployments.
exec 9>/var/lock/app-dev-deploy.lock
flock -w 900 9

apt-get update
apt-get install -y ca-certificates curl docker.io unzip python3 python3-psycopg2
systemctl enable --now docker
if ! command -v aws >/dev/null; then
  CLI_DIR="$(mktemp -d)"
  curl --fail --show-error --location --retry 5 \
    https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip --output "$CLI_DIR/aws.zip"
  unzip -q "$CLI_DIR/aws.zip" -d "$CLI_DIR"
  "$CLI_DIR/aws/install" --bin-dir /usr/local/bin --install-dir /usr/local/aws-cli
  rm -rf "$CLI_DIR"
fi
curl --fail --show-error --location --retry 5 \
  https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem \
  --output /etc/ssl/certs/rds-global-bundle.pem

# Terraform supplies connection metadata, never credentials.
install -d -m 0750 /etc/app-dev
printf '%s' "$APP_RUNTIME_CONFIG" > /etc/app-dev/runtime.env
chmod 0600 /etc/app-dev/runtime.env

if docker container inspect app-dev >/dev/null 2>&1; then
  # Association updates/reboots must preserve the release selected by app delivery.
  docker start app-dev >/dev/null
else
  CONFIG="$(mktemp -d)"
  trap 'rm -rf "$CONFIG"' EXIT
  aws ecr get-login-password --region "$AWS_DEFAULT_REGION" \
    | docker --config "$CONFIG" login --username AWS --password-stdin "${APP_REPOSITORY_URL%%/*}"
  docker --config "$CONFIG" pull "$APP_REPOSITORY_URL:latest"
  # Resolve latest once and run its immutable digest on a fresh instance.
  IMAGE=$(docker image inspect "$APP_REPOSITORY_URL:latest" | python3 -c \
    'import json, os, sys; print(next(d for d in json.load(sys.stdin)[0]["RepoDigests"] if d.startswith(os.environ["APP_REPOSITORY_URL"] + "@sha256:")))')
  docker run --detach --name app-dev --restart unless-stopped \
    --env-file /etc/app-dev/runtime.env \
    --publish 8000:8000 \
    --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m \
    --cap-drop ALL --security-opt no-new-privileges=true \
    --log-opt max-size=10m --log-opt max-file=3 "$IMAGE"
fi
curl --fail --show-error --retry 15 --retry-connrefused --retry-delay 2 \
  --max-time 3 http://127.0.0.1:8000/health
echo 'Backend bootstrap complete; database migrations run separately in App dev.'
