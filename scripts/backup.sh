#!/usr/bin/env bash
# Database backup with integrity checks, rotation, optional file archives,
# off-site copy and alerting.
#
# Default behaviour is unchanged: dump the Postgres database to ./backups,
# verify it, keep the newest BACKUP_KEEP dumps, and exit non-zero on failure.
# New capabilities are opt-in through environment variables.
#
# Usage: ./scripts/backup.sh
# Env:
#   BACKUP_DIR              output directory (default ./backups)
#   BACKUP_KEEP / KEEP      number of dumps/archives to keep (default 14)
#   OFFSITE_CMD             command run via bash -c with artifact path as $1
#   ALERT_CMD               command run via bash -c with status ($1) and message ($2)
#   EXTRA_PATHS             space-separated files/dirs to archive as tar.gz
#   EXTRA_INCLUDE_SECRETS   set to 1 to include .env/secrets (not recommended)
#   BACKUP_MIN_FREE_MB      minimum free space required before starting (default 1024)
#   LOG_FILE                log file (default $BACKUP_DIR/backup.log)
#   LOCK_FILE               flock file (default $BACKUP_DIR/.backup.lock)
#   COMPOSE_CMD             compose command (default "docker compose")
#   DRY_RUN                 set to 1 to print the plan without writing backups
set -euo pipefail
cd "$(dirname "$0")/.."

BACKUP_DIR="${BACKUP_DIR:-./backups}"
BACKUP_KEEP="${BACKUP_KEEP:-${KEEP:-14}}"
BACKUP_MIN_FREE_MB="${BACKUP_MIN_FREE_MB:-1024}"
LOCK_FILE="${LOCK_FILE:-$BACKUP_DIR/.backup.lock}"
LOG_FILE="${LOG_FILE:-$BACKUP_DIR/backup.log}"
COMPOSE_CMD="${COMPOSE_CMD:-docker compose}"
read -r -a COMPOSE <<< "$COMPOSE_CMD"

mkdir -p "$BACKUP_DIR"
touch "$LOG_FILE"
exec > >(tee -a "$LOG_FILE") 2>&1

log() { printf '%s %s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" "$*"; }
warn() { log "WARN: $*" >&2; }

die() {
  log "ERROR: $*" >&2
  exit 1
}

run_alert() {
  local status="$1" message="$2"
  [[ -n "${ALERT_CMD:-}" ]] || return 0
  log "==> Sending $status alert"
  if ! bash -c "$ALERT_CMD" _ "$status" "$message"; then
    warn "ALERT_CMD failed"
  fi
}

on_exit() {
  local rc=$?
  if (( rc != 0 )); then
    run_alert failure "backup failed on $(hostname) (exit $rc); see $LOG_FILE"
  fi
}
trap on_exit EXIT

# Load only the database identifiers from .env; never source secrets.
if [[ -f .env ]]; then
  POSTGRES_USER=$(grep -E '^POSTGRES_USER=' .env | head -n1 | cut -d= -f2- || true)
  POSTGRES_DB=$(grep -E '^POSTGRES_DB=' .env | head -n1 | cut -d= -f2- || true)
fi
POSTGRES_USER="${POSTGRES_USER:-sensing}"
POSTGRES_DB="${POSTGRES_DB:-sensing}"

[[ "$BACKUP_KEEP" =~ ^[0-9]+$ ]] || die "BACKUP_KEEP must be an integer"
(( BACKUP_KEEP >= 1 )) || die "BACKUP_KEEP must be at least 1"
[[ "$BACKUP_MIN_FREE_MB" =~ ^[0-9]+$ ]] || die "BACKUP_MIN_FREE_MB must be an integer"

command -v flock >/dev/null 2>&1 || die "flock not found (install util-linux)"

# Serialise backups. The lock file is intentionally kept between runs.
exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  die "another backup is already running (lock: $LOCK_FILE)"
fi

# Refuse to start when the target filesystem is nearly full.
avail_kb=$(df -Pk "$BACKUP_DIR" | awk 'NR==2 {print $4}')
[[ "$avail_kb" =~ ^[0-9]+$ ]] || die "could not determine free space for $BACKUP_DIR"
avail_mb=$(( avail_kb / 1024 ))
log "==> Free space in $BACKUP_DIR: ${avail_mb} MB (minimum ${BACKUP_MIN_FREE_MB} MB)"
(( avail_mb >= BACKUP_MIN_FREE_MB )) || die "not enough free space in $BACKUP_DIR"

STAMP=$(date -u +%Y%m%d_%H%M%S)
OUT="$BACKUP_DIR/${POSTGRES_DB}_${STAMP}.dump"
EXTRA_OUT="$BACKUP_DIR/${POSTGRES_DB}_${STAMP}_extra.tar.gz"

if [[ "${DRY_RUN:-0}" == "1" ]]; then
  log "DRY_RUN=1: would dump ${POSTGRES_DB} to $OUT"
  if [[ -n "${EXTRA_PATHS:-}" ]]; then
    log "DRY_RUN=1: would archive EXTRA_PATHS to $EXTRA_OUT"
  fi
  if [[ -n "${OFFSITE_CMD:-}" ]]; then
    log "DRY_RUN=1: would run OFFSITE_CMD for each artifact"
  fi
  log "DRY_RUN=1: no files written"
  exit 0
fi

log "==> Dumping $POSTGRES_DB (custom format, compressed)"
if ! "${COMPOSE[@]}" exec -T postgres pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB" > "$OUT"; then
  rm -f "$OUT"
  die "pg_dump failed"
fi
[[ -s "$OUT" ]] || die "dump is empty"

if [[ "$(head -c 5 "$OUT")" != "PGDMP" ]]; then
  rm -f "$OUT"
  die "dump failed PGDMP integrity check"
fi

log "==> Verifying SHA-256"
sha256sum "$OUT" > "$OUT.sha256"
if ! sha256sum -c "$OUT.sha256" >/dev/null 2>&1; then
  rm -f "$OUT" "$OUT.sha256"
  die "SHA-256 verification failed"
fi

log "==> Checking dump readability (pg_restore -l)"
if ! "${COMPOSE[@]}" exec -T postgres pg_restore -l < "$OUT" >/dev/null; then
  rm -f "$OUT" "$OUT.sha256"
  die "pg_restore -l could not read the dump"
fi

log "==> Backup written: $OUT ($(du -h "$OUT" | cut -f1), sha256 OK, pg_restore -l OK)"

if [[ -n "${EXTRA_PATHS:-}" ]]; then
  log "==> Archiving EXTRA_PATHS: $EXTRA_PATHS"
  read -r -a EXTRA_ITEMS <<< "$EXTRA_PATHS"
  backup_real=$(realpath -m "$BACKUP_DIR")
  for path in "${EXTRA_ITEMS[@]}"; do
    [[ -e "$path" ]] || die "EXTRA_PATHS entry not found: $path"
    path_real=$(realpath -m "$path")
    if [[ "$path_real" == "$backup_real" || "$path_real" == "$backup_real"/* || "$backup_real" == "$path_real"/* ]]; then
      die "EXTRA_PATHS must not overlap BACKUP_DIR: $path"
    fi
  done

  TAR_EXCLUDES=()
  if [[ "${EXTRA_INCLUDE_SECRETS:-0}" != "1" ]]; then
    TAR_EXCLUDES+=(
      --exclude='.env' --exclude='*/.env'
      --exclude='.env.*' --exclude='*/.env.*'
      --exclude='*.pem' --exclude='*.key'
      --exclude='*id_rsa*' --exclude='*id_ed25519*'
      --exclude='*/secrets/*' --exclude='secrets'
    )
  else
    warn "EXTRA_INCLUDE_SECRETS=1: secrets may be included; encrypt and keep this archive offline"
  fi

  if ! tar -czf "$EXTRA_OUT" "${TAR_EXCLUDES[@]}" -- "${EXTRA_ITEMS[@]}"; then
    rm -f "$EXTRA_OUT"
    die "tar failed for EXTRA_PATHS"
  fi
  [[ -s "$EXTRA_OUT" ]] || die "extra archive is empty"
  if ! tar -tzf "$EXTRA_OUT" >/dev/null; then
    rm -f "$EXTRA_OUT"
    die "extra archive failed tar -t validation"
  fi

  sha256sum "$EXTRA_OUT" > "$EXTRA_OUT.sha256"
  if ! sha256sum -c "$EXTRA_OUT.sha256" >/dev/null 2>&1; then
    rm -f "$EXTRA_OUT" "$EXTRA_OUT.sha256"
    die "extra archive SHA-256 verification failed"
  fi
  log "==> Extra archive written: $EXTRA_OUT ($(du -h "$EXTRA_OUT" | cut -f1))"
fi

offsite() {
  local file="$1"
  [[ -n "${OFFSITE_CMD:-}" ]] || return 0
  log "==> Off-site copy: $file"
  if ! bash -c "$OFFSITE_CMD" _ "$file"; then
    die "OFFSITE_CMD failed for $file"
  fi
}

# Copy off-site before rotation so a failed off-site run keeps old local copies.
offsite "$OUT"
if [[ -n "${EXTRA_PATHS:-}" ]]; then
  offsite "$EXTRA_OUT"
fi

rotate_pattern() {
  local pattern="$1"
  local files=() sorted=()
  shopt -s nullglob
  files=("$BACKUP_DIR"/$pattern)
  shopt -u nullglob
  (( ${#files[@]} > BACKUP_KEEP )) || return 0
  mapfile -t sorted < <(ls -1t -- "${files[@]}" 2>/dev/null || true)
  for old in "${sorted[@]:BACKUP_KEEP}"; do
    rm -f "$old" "$old.sha256"
    log "    removed $old"
  done
}

log "==> Rotating: keeping newest $BACKUP_KEEP backups"
rotate_pattern "${POSTGRES_DB}_*.dump"
rotate_pattern "${POSTGRES_DB}_*_extra.tar.gz"

run_alert success "backup completed on $(hostname): $OUT"
log "Backup complete."
