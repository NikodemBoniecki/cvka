#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 || ! "$1" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Expected one full Git commit SHA" >&2
  exit 64
fi

readonly target_sha="$1"
readonly repo="/home/nikodem/cvka-deploy"
readonly candidate="cvka-anonymous-candidate"
readonly compose=(docker compose -p cvka -f "$repo/docker-compose.yml" -f "$repo/docker-compose.production.yml" --project-directory "$repo")

export BIND_ADDRESS=127.0.0.1
export PORT=3310

if ! docker volume inspect cvka-anonymous_resume-data >/dev/null 2>&1; then
  echo "Public CVKA data volume cvka-anonymous_resume-data is missing" >&2
  exit 1
fi

if ! docker inspect "$candidate" >/dev/null 2>&1; then
  echo "Current public CVKA container $candidate is missing; refusing to replace it without a rollback target" >&2
  exit 1
fi

# Build while the current public version is still serving requests.
"${compose[@]}" build

# Release 3310 and the old 3300 deployment. The named data volumes are retained.
docker stop "$candidate" >/dev/null
"${compose[@]}" down --remove-orphans

if ! "${compose[@]}" up -d --no-build --remove-orphans; then
  docker start "$candidate" >/dev/null 2>&1 || true
  exit 1
fi

for attempt in {1..60}; do
  if curl --fail --silent http://127.0.0.1:3310/api/v1/health >/dev/null; then
    docker rm "$candidate" >/dev/null
    echo "CVKA is healthy at commit $target_sha on port 3310"
    exit 0
  fi
  sleep 5
done

"${compose[@]}" logs --tail 100
"${compose[@]}" down --remove-orphans || true
docker start "$candidate" >/dev/null 2>&1 || true
exit 1
