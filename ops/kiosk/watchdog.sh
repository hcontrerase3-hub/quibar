#!/bin/bash
set -Eeuo pipefail

# Sonda local de salud cada 60 s (KPI K01): verifica /api/quibar/health y /api/quibar/catalog.
QUIBAR_PORT="${QUIBAR_PORT:-8000}"
BASE_URL="${QUIBAR_WATCHDOG_URL:-http://127.0.0.1:${QUIBAR_PORT}}"
TIMEOUT="${QUIBAR_WATCHDOG_TIMEOUT:-5}"
THRESHOLD="${QUIBAR_WATCHDOG_THRESHOLD:-2}"
STATE_DIR="${QUIBAR_WATCHDOG_STATE_DIR:-/run/quibar-watchdog}"
SERVICE_NAME="${QUIBAR_WATCHDOG_SERVICE:-quibar-compose.service}"
DRY_RUN="${QUIBAR_WATCHDOG_DRY_RUN:-0}"

mkdir -p "$STATE_DIR"
counter_file="$STATE_DIR/failures"
failures=0
if [[ -f "$counter_file" ]]; then
  raw="$(cat "$counter_file" 2>/dev/null || echo 0)"
  [[ "$raw" =~ ^[0-9]+$ ]] && failures="$raw"
fi

check_endpoints() {
  local health_body
  health_body="$(curl --fail --silent --show-error --max-time "$TIMEOUT" "$BASE_URL/api/quibar/health")" || return 1
  grep -q '"status"[[:space:]]*:[[:space:]]*"ok"' <<< "$health_body" || return 1
  curl --fail --silent --show-error --max-time "$TIMEOUT" -o /dev/null "$BASE_URL/api/quibar/catalog" || return 1
  return 0
}

if check_endpoints; then
  if (( failures > 0 )); then
    echo "[quibar-watchdog] Servicio recuperado en $BASE_URL tras $failures fallo(s) previo(s)."
  fi
  echo 0 > "$counter_file"
  exit 0
fi

failures=$((failures + 1))
echo "$failures" > "$counter_file"
echo "[quibar-watchdog] Fallo de sonda ($failures/$THRESHOLD) en $BASE_URL ($(date -u +%Y-%m-%dT%H:%M:%SZ))" >&2

if (( failures >= THRESHOLD )); then
  echo "[quibar-watchdog] Umbral alcanzado; reiniciando $SERVICE_NAME" >&2
  echo 0 > "$counter_file"
  if [[ "$DRY_RUN" == "1" ]]; then
    echo "[quibar-watchdog] DRY_RUN=1: omitiendo systemctl restart $SERVICE_NAME" >&2
    exit 0
  fi
  if command -v systemctl >/dev/null 2>&1; then
    systemctl restart "$SERVICE_NAME"
    if [[ "${QUIBAR_WATCHDOG_RESTART_BROWSER:-0}" == "1" ]] && id -u quibar-kiosk >/dev/null 2>&1; then
      uid="$(id -u quibar-kiosk)"
      runuser -u quibar-kiosk -- env XDG_RUNTIME_DIR="/run/user/$uid" systemctl --user restart quibar-browser.service || true
    fi
  fi
fi

exit 1
