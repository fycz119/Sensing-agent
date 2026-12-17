#!/usr/bin/env bash
# Verify the latest (or a specific) Postgres backup without touching production.
#
# Usage: ./scripts/verify-backup.sh [dump-file]
# Env:
#   BACKUP_DIR              backup directory (default ./backups)
#   BACKUP_MAX_AGE_HOURS    fail if the dump is older than this (default 26; 0 disables)
#   ALLOW_STALE             set to 1 to report stale backups without failing
#   ALLOW_MISSING_SHA256    set to 1 to create a missing .sha256 sidecar
#   DRILL                   set to 1 to restore into a temporary database and check it
#   DRILL_KEEP              set to 1 to keep the temporary database for inspection
#   COMPOSE_CMD             compose command (default "docker compose")
set -euo pipefail
cd "$(dirname "$0")/.."

BACKUP_DIR="${BACKUP_DIR:-./backups}"
BACKUP_MAX_AGE_HOURS="${BACKUP_MAX_AGE_HOURS:-26}"
COMPOSE_CMD="${COMPOSE_CMD:-docker compose}"
read -r -a COMPOSE <<< "$COMPOSE_CMD"

log() { printf '%s %s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" "$*"; }
warn() { log "WARN: $*" >&2; }

die() {
  log "ERROR: $*" >&2
  exit 1
}

if [[ -f .env ]]; then
  POSTGRES_USER=$(grep -E '^POSTGRES_USER=' .env | head -n1 | cut -d= -f2- || true)
  POSTGRES_DB=$(grep -E '^POSTGRES_DB=' .env | head -n1 | cut -d= -f2- || true)
fi
POSTGRES_USER="${POSTGRES_USER:-sensing}"
POSTGRES_DB="${POSTGRES_DB:-sensing}"

[[ "$BACKUP_MAX_AGE_HOURS" =~ ^[0-9]+$ ]] || die "BACKUP_MAX_AGE_HOURS must be an integer"

if [[ $# -gt 0 ]]; then
  DUMP="$1"
else
  mapfile -t DUMPS < <(ls -1t "$BACKUP_DIR"/"${POSTGRES_DB}"_*.dump 2>/dev/null || true)
  (( ${#DUMPS[@]} > 0 )) || die "no backups found in $BACKUP_DIR"
  DUMP="${DUMPS[0]}"
fi
[[ -f "$DUMP" ]] || die "dump file not found: $DUMP"

RESULT=OK
mark_ok() { printf '    %-20s OK%s\n' "$1" "${2:+ ($2)}"; }
mark_fail() {
  RESULT=FAIL
  printf '    %-20s FAIL: %s\n' "$1" "$2" >&2
}

now=$(date +%s)
mtime=$(stat -c %Y "$DUMP" 2>/dev/null || echo "$now")
age_seconds=$(( now - mtime ))
(( age_seconds >= 0 )) || age_seconds=0
age_hours_int=$(( age_seconds / 3600 ))
age_hours=$(awk -v s="$age_seconds" 'BEGIN { printf "%.1f", s / 3600 }')
size_bytes=$(wc -c < "$DUMP")

printf 'backup=%s\n' "$DUMP"
printf 'size_bytes=%s\n' "$size_bytes"
printf 'age_hours=%s\n' "$age_hours"

if [[ "$(head -c 5 "$DUMP")" == "PGDMP" ]]; then
  mark_ok pgdmp
else
  mark_fail pgdmp "not a pg_dump custom-format file"
fi

if [[ -f "$DUMP.sha256" ]]; then
  if sha256sum -c "$DUMP.sha256" >/dev/null 2>&1; then
    mark_ok sha256
  else
    mark_fail sha256 "checksum mismatch"
  fi
elif [[ "${ALLOW_MISSING_SHA256:-0}" == "1" ]]; then
  sha256sum "$DUMP" > "$DUMP.sha256"
  mark_ok sha256 "sidecar created"
else
  mark_fail sha256 "missing $DUMP.sha256"
fi

if "${COMPOSE[@]}" exec -T postgres pg_restore -l < "$DUMP" >/dev/null 2>&1; then
  mark_ok pg_restore_list
else
  mark_fail pg_restore_list "pg_restore -l failed"
fi

if (( BACKUP_MAX_AGE_HOURS > 0 )); then
  if (( age_hours_int > BACKUP_MAX_AGE_HOURS )); then
    if [[ "${ALLOW_STALE:-0}" == "1" ]]; then
      mark_ok age "stale, ALLOW_STALE=1"
    else
      mark_fail age "older than ${BACKUP_MAX_AGE_HOURS}h"
    fi
  else
    mark_ok age
  fi
fi

if [[ "$RESULT" != "OK" ]]; then
  printf 'result=FAIL\n' >&2
  die "backup verification failed"
fi

if [[ "${DRILL:-0}" == "1" ]]; then
  log "==> DRILL=1: restoring into a temporary database (production is not touched)"
  TARGET="sensing_verify_$(date -u +%Y%m%d_%H%M%S)_$$"
  [[ "$TARGET" == sensing_verify_* ]] || die "refusing unexpected drill database name"
  [[ "$TARGET" != "$POSTGRES_DB" ]] || die "refusing to restore over the production database"

  DRILL_TARGET=""
  cleanup_drill() {
    if [[ -n "${DRILL_TARGET:-}" && "${DRILL_KEEP:-0}" != "1" ]]; then
      log "==> Dropping temporary drill database: $DRILL_TARGET"
      "${COMPOSE[@]}" exec -T postgres psql -U "$POSTGRES_USER" -d postgres \
        -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS \"$DRILL_TARGET\";" >/dev/null 2>&1 \
        || warn "could not drop temporary database $DRILL_TARGET; drop it manually"
    fi
  }
  trap cleanup_drill EXIT

  "${COMPOSE[@]}" exec -T postgres psql -U "$POSTGRES_USER" -d postgres \
    -v ON_ERROR_STOP=1 -c "CREATE DATABASE \"$TARGET\" OWNER \"$POSTGRES_USER\";" \
    || die "could not create temporary database $TARGET"
  DRILL_TARGET="$TARGET"

  "${COMPOSE[@]}" exec -T postgres psql -U "$POSTGRES_USER" -d "$TARGET" \
    -v ON_ERROR_STOP=1 -c "CREATE EXTENSION IF NOT EXISTS vector;" \
    || die "could not enable vector extension in $TARGET"

  "${COMPOSE[@]}" exec -T postgres pg_restore -U "$POSTGRES_USER" -d "$TARGET" \
    --exit-on-error --no-owner --no-privileges --no-comments < "$DUMP" \
    || die "pg_restore failed for $TARGET"

  ext_version=$("${COMPOSE[@]}" exec -T postgres psql -U "$POSTGRES_USER" -d "$TARGET" \
    -tAc "SELECT extversion FROM pg_extension WHERE extname = 'vector';" 2>/dev/null || true)
  [[ -n "$ext_version" ]] || die "vector extension missing in $TARGET"
  mark_ok drill_vector "version=$ext_version"

  for table in articles events briefings trend_snapshots startup_signals opportunities research_reports users; do
    count=$("${COMPOSE[@]}" exec -T postgres psql -U "$POSTGRES_USER" -d "$TARGET" \
      -tAc "SELECT count(*) FROM ${table};" 2>/dev/null || true)
    [[ "$count" =~ ^[0-9]+$ ]] || die "row count check failed for table ${table}"
    mark_ok "drill_${table}" "rows=$count"
  done

  if [[ "${DRILL_KEEP:-0}" == "1" ]]; then
    log "==> DRILL_KEEP=1: keeping temporary database $TARGET (drop it manually)"
  fi
  log "==> Drill restore completed and temporary database will be dropped"
fi

printf 'result=OK\n'
log "VERIFY OK"
