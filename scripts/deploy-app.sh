#!/bin/bash
# Runs as root on Ubuntu through SSM, never on the GitHub worker.
set -euo pipefail
IMAGE="$1"
REGION="$2"
# Terraform fixes the expected repository in the custom document, not the caller.
[[ "$IMAGE" == "${APP_REPOSITORY_URL:?Missing expected ECR repository}"@sha256:* ]]
[[ "${IMAGE##*@}" =~ ^sha256:[a-f0-9]{64}$ ]]
# Avoid racing first-boot Docker setup or another deployment.
if ! cloud-init status --wait; then
  cloud-init status --long || true
  echo 'Cloud-init finished with errors; checking deployment prerequisites.' >&2
fi
command -v aws
command -v docker
command -v python3
[[ -r /etc/app-dev/runtime.env ]] || { echo 'Runtime database configuration is missing; publish the updated Terraform document first.' >&2; exit 1; }
systemctl is-active --quiet docker
exec 9>/var/lock/app-dev-deploy.lock
flock -w 60 9
CONFIG=$(mktemp -d)
trap 'rm -rf "$CONFIG"' EXIT
aws ecr get-login-password --region "$REGION" |
  docker --config "$CONFIG" login --username AWS --password-stdin "${IMAGE%%/*}"
docker --config "$CONFIG" pull "$IMAGE"
# Parse JSON so Docker templates cannot be mistaken for SSM parameters.
EXPECTED=$(docker image inspect "$IMAGE" | python3 -c 'import json, sys; print(json.load(sys.stdin)[0]["Id"])')
# Preserve the old container, including its exact settings, until health passes.
docker container inspect app-dev-previous >/dev/null 2>&1 && {
  echo 'Previous rollback container exists; inspect it before retrying.' >&2
  exit 1
}
HAD_PREVIOUS=false
if docker container inspect app-dev >/dev/null 2>&1; then
  docker stop app-dev
  docker rename app-dev app-dev-previous
  HAD_PREVIOUS=true
fi
rollback() {
  echo 'Deployment failed; restoring previous container.' >&2
  docker logs --tail 30 app-dev 2>&1 || true
  docker rm -f app-dev >/dev/null 2>&1 || true
  if "$HAD_PREVIOUS"; then
    docker rename app-dev-previous app-dev
    docker start app-dev
  fi
}
trap 'rollback; rm -rf "$CONFIG"' ERR

docker run --detach --name app-dev --restart unless-stopped \
  --env-file /etc/app-dev/runtime.env \
  --publish 8000:8000 \
  --read-only --tmpfs /tmp:rw,noexec,nosuid,size=64m \
  --cap-drop ALL --security-opt no-new-privileges=true \
  --log-opt max-size=10m --log-opt max-file=3 "$IMAGE"
curl --fail --silent --show-error --retry 15 --retry-all-errors --retry-delay 2 \
  --max-time 3 http://127.0.0.1:8000/health
[[ "$(docker inspect app-dev | python3 -c 'import json, sys; print(json.load(sys.stdin)[0]["Image"])')" == "$EXPECTED" ]]
trap - ERR
if "$HAD_PREVIOUS"; then docker rm app-dev-previous; fi
printf '\nDeployed %s\n' "$IMAGE"
