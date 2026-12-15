#!/usr/bin/env bash
set -Eeuo pipefail

# Pull-based updater for Quibar on nicolas-gserver.
# Checks GHCR for a newer image digest, updates app/maintenance/nginx,
# verifies healthcheck, and rolls back automatically on failure.

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_DIR="$(cd -- "$SCRIPT_DIR/../.." && pwd -P)"
cd "$REPO_DIR"

ENV_FILE="${QUIBAR_ENV_FILE:-.quibar/production.env}"
PROJECT="${QUIBAR_PROJECT:-quibar}"
LOCK_FILE="${QUIBAR_LOCK_FILE:-/tmp/quibar-updater.lock}"

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  echo "[quibar-updater] Another update is already running; exiting."
  exit 0
fi

if [[ ! -f "$ENV_FILE" ]]; then
  echo "[quibar-updater] Missing env file: $ENV_FILE" >&2
  exit 1
fi

get_env() {
  local key="$1" default="${2:-}" val
  val="$(sed -n "s/^${key}=//p" "$ENV_FILE" | tail -n 1 | tr -d '\r')"
  printf '%s' "${val:-$default}"
}

IMAGE="$(get_env QUIBAR_IMAGE ghcr.io/hcontrerase3-hub/quibar:main)"
PORT="$(get_env QUIBAR_PORT 8000)"
HEALTH_URL="http://127.0.0.1:${PORT}/api/quibar/health"

dc=(docker compose --project-name "$PROJECT" --env-file "$ENV_FILE" -f compose.yaml -f compose.prod.yaml)

current_id="$(docker image inspect --format '{{.Id}}' "$IMAGE" 2>/dev/null || true)"
previous_running_id="$(docker inspect --format '{{.Image}}' "${PROJECT}-app-1" 2>/dev/null || true)"

echo "[quibar-updater] Pulling ${IMAGE}..."
docker pull -q "$IMAGE" >/dev/null
new_id="$(docker image inspect --format '{{.Id}}' "$IMAGE" 2>/dev/null || true)"

if [[ -n "$current_id" && "$current_id" == "$new_id" && "$previous_running_id" == "$new_id" ]]; then
  echo "[quibar-updater] Image unchanged (${new_id:0:19})."
  exit 0
fi

echo "[quibar-updater] New image detected (${new_id:0:19}); updating stack..."

# Sync compose/nginx config changes from main if repo is clean
if [[ -d .git ]] && git diff --quiet && git diff --cached --quiet; then
  git pull --ff-only origin main || echo "[quibar-updater] git pull skipped/failed; continuing with current files."
fi

rollback() {
  if [[ -n "$previous_running_id" && "$previous_running_id" != "$new_id" ]]; then
    echo "[quibar-updater] Healthcheck failed! Rolling back to ${previous_running_id:0:19}..." >&2
    docker tag "$previous_running_id" "$IMAGE"
    "${dc[@]}" up -d --no-build --force-recreate app maintenance nginx || true
  fi
}

"${dc[@]}" up -d --no-build --force-recreate app maintenance nginx

healthy=0
for _ in $(seq 1 30); do
  if curl -fsS --max-time 3 "$HEALTH_URL" >/dev/null 2>&1; then
    healthy=1
    break
  fi
  sleep 2
done

if [[ "$healthy" != 1 ]]; then
  rollback
  exit 1
fi

echo "[quibar-updater] Update successful and healthy (${new_id:0:19})."
docker image prune -f --filter "until=24h" >/dev/null 2>&1 || true
