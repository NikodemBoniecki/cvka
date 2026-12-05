#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 || ! "$1" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Expected one full Git commit SHA" >&2
  exit 64
fi

readonly target_sha="$1"
readonly repo="/home/nikodem/cvka-deploy"
readonly container="resume-matcher"
readonly rollback_image="cvka:rollback-${target_sha}"
readonly compose=(docker compose -p cvka -f "$repo/docker-compose.yml" -f "$repo/docker-compose.production.yml" --project-directory "$repo")

export BIND_ADDRESS=127.0.0.1
export PORT=3310

if ! docker volume inspect cvka-anonymous_resume-data >/dev/null 2>&1; then
  echo "Public CVKA data volume cvka-anonymous_resume-data is missing" >&2
  exit 1
fi

if ! docker inspect "$container" >/dev/null 2>&1; then
  echo "Current public CVKA container $container is missing; refusing to deploy without a rollback target" >&2
  exit 1
fi

# Keep the exact running image available if the new container fails its health check.
readonly previous_image="$(docker inspect --format='{{.Image}}' "$container")"
docker image tag "$previous_image" "$rollback_image"

# Build while the current public version is still serving requests.
"${compose[@]}" build

# Recreate the service in place. Compose keeps the named data volumes attached.
if ! "${compose[@]}" up -d --no-build --remove-orphans; then
  docker image tag "$previous_image" cvka:latest
  "${compose[@]}" up -d --no-build || true
  exit 1
fi

for attempt in {1..60}; do
  if curl --fail --silent http://127.0.0.1:3310/api/v1/health >/dev/null; then
    echo "CVKA is healthy at commit $target_sha on port 3310"
    exit 0
  fi
  sleep 5
done

"${compose[@]}" logs --tail 100
docker image tag "$previous_image" cvka:latest
"${compose[@]}" up -d --no-build --remove-orphans || true
exit 1
