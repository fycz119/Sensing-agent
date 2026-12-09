#!/usr/bin/env bash
# Database backup with rotation (PART 17).
# Usage: ./scripts/backup.sh
# Env:   BACKUP_DIR (default ./backups), BACKUP_KEEP (default 14 files),
#        OFFSITE_CMD (optional; receives the dump path as $1, e.g. an rclone copy wrapper)
set -euo pipefail
cd "$(dirname "$0")/.."

BACKUP_DIR="${BACKUP_DIR:-./backups}"
BACKUP_KEEP="${BACKUP_KEEP:-14}"
mkdir -p "$BACKUP_DIR"

# Load POSTGRES_* from .env without exporting unrelated secrets.
if [[ -f .env ]]; then
  POSTGRES_USER=$(grep -E '^POSTGRES_USER=' .env | cut -d= -f2-)
  POSTGRES_DB=$(grep -E '^POSTGRES_DB=' .env | cut -d= -f2-)
fi
POSTGRES_USER="${POSTGRES_USER:-sensing}"
POSTGRES_DB="${POSTGRES_DB:-sensing}"

STAMP=$(date -u +%Y%m%d_%H%M%S)
OUT="$BACKUP_DIR/${POSTGRES_DB}_${STAMP}.dump"

echo "==> Dumping $POSTGRES_DB (custom format, compressed)"
docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB" > "$OUT"

# Integrity: a valid custom-format dump starts with PGDMP.
if [[ "$(head -c 5 "$OUT")" != "PGDMP" ]]; then
  echo "ERROR: dump failed integrity check, removing partial file" >&2
  rm -f "$OUT"
  exit 1
fi
sha256sum "$OUT" > "$OUT.sha256"
echo "==> Backup written: $OUT ($(du -h "$OUT" | cut -f1))"

echo "==> Rotating: keeping newest $BACKUP_KEEP backups"
ls -1t "$BACKUP_DIR"/${POSTGRES_DB}_*.dump 2>/dev/null | tail -n +$((BACKUP_KEEP + 1)) | while read -r old; do
  rm -f "$old" "$old.sha256"
  echo "    removed $old"
done

if [[ -n "${OFFSITE_CMD:-}" ]]; then
  echo "==> Off-site copy via OFFSITE_CMD"
  bash -c "$OFFSITE_CMD \"\$1\"" _ "$OUT"
fi
echo "Backup complete."