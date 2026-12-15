#!/bin/bash
set -Eeuo pipefail

# Respaldo diario automatizado de Quíbar (RPO <= 24 h) con rotación local y copia externa opcional.
QUIBAR_ROOT="${QUIBAR_ROOT:-/opt/quibar}"
BACKUP_DIR="${QUIBAR_BACKUP_DIR:-$QUIBAR_ROOT/backups}"
RETENTION="${QUIBAR_BACKUP_RETENTION:-14}"
EXTERNAL_DIR="${QUIBAR_BACKUP_EXTERNAL_DIR:-}"

umask 077
mkdir -p "$BACKUP_DIR"

timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
target="$BACKUP_DIR/daily-$timestamp.tar.gz"

echo "[quibar-backup] Iniciando respaldo diario en $target"
"$QUIBAR_ROOT/quibar" respaldo "$target"
chmod 600 "$target"

if [[ -n "$EXTERNAL_DIR" ]]; then
  if [[ -d "$EXTERNAL_DIR" && -w "$EXTERNAL_DIR" ]]; then
    cp -f "$target" "$EXTERNAL_DIR/$(basename "$target")"
    chmod 600 "$EXTERNAL_DIR/$(basename "$target")"
    echo "[quibar-backup] Copia externa guardada en $EXTERNAL_DIR/$(basename "$target")"
  else
    echo "[quibar-backup] Aviso: destino externo no disponible ($EXTERNAL_DIR); respaldo conservado en $target" >&2
  fi
fi

# Rotación: conservar los últimos RETENTION respaldos daily-*.tar.gz
if [[ "$RETENTION" =~ ^[0-9]+$ && "$RETENTION" -gt 0 ]]; then
  mapfile -t archives < <(find "$BACKUP_DIR" -maxdepth 1 -type f -name 'daily-*.tar.gz' -printf '%T@ %p\n' | sort -rn | awk '{print $2}')
  if (( ${#archives[@]} > RETENTION )); then
    for old in "${archives[@]:RETENTION}"; do
      rm -f -- "$old"
      echo "[quibar-backup] Respaldo antiguo eliminado por retención: $old"
    done
  fi
fi

echo "[quibar-backup] Respaldo diario completado correctamente."
