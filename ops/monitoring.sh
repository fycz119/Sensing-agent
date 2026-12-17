#!/usr/bin/env bash
# Read-only host/service monitoring for Sensing.
#
# Checks docker compose container state/health, Postgres availability and
# connection pressure, disk usage, latest backup age, and optional URLs.
# It never writes to the database or changes container state.
#
# Usage: ./ops/monitoring.sh
# Env:
#   COMPOSE_CMD             compose command (default "docker compose")
#   MONITOR_SERVICES        space-separated services to inspect
#   POSTGRES_USER / POSTGRES_DB  read from .env when present
#   PG_CONN_WARN_PCT        alert when connections reach this percent (default 80)
#   DISK_PATHS              space-separated paths to check (default "/")
#   DISK_WARN_PCT           alert at this usage percent (default 85)
#   BACKUP_DIR              backup directory (default ./backups)
#   BACKUP_MAX_AGE_HOURS    alert when the newest dump is older (default 26)
#   PUBLIC_URLS             space-separated URLs to check (default empty)
#   LOCAL_URLS              space-separated local URLs to check (default empty)
#   URL_TIMEOUT_SECONDS     curl timeout (default 10)
#   ALERT_CMD               optional command run with status ($1) and message ($2)
#   DRY_RUN                 set to 1 to run checks but suppress alerts and exit 0
set -euo pipefail
cd "$(dirname "$0")/.."

COMPOSE_CMD="${COMPOSE_CMD:-docker compose}"
read -r -a COMPOSE <<< "$COMPOSE_CMD"
read -r -a SERVICES <<< "${MONITOR_SERVICES:-postgres redis backend frontend worker-ingestion worker-research beat}"
read -r -a DISK_PATHS_ARR <<< "${DISK_PATHS:-/}"
PG_CONN_WARN_PCT="${PG_CONN_WARN_PCT:-80}"
DISK_WARN_PCT="${DISK_WARN_PCT:-85}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
BACKUP_MAX_AGE_HOURS="${BACKUP_MAX_AGE_HOURS:-26}"
URL_TIMEOUT_SECONDS="${URL_TIMEOUT_SECONDS:-10}"

if [[ -f .env ]]; then
  POSTGRES_USER=$(grep -E '^POSTGRES_USER=' .env | head -n1 | cut -d= -f2- || true)
  POSTGRES_DB=$(grep -E '^POSTGRES_DB=' .env | head -n1 | cut -d= -f2- || true)
fi
POSTGRES_USER="${POSTGRES_USER:-sensing}"
POSTGRES_DB="${POSTGRES_DB:-sensing}"

log() { printf '%s %s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" "$*"; }
ok() { log "OK: $*"; }
warn() { log "WARN: $*"; }

FAILURES=0
fail() {
  log "FAIL: $*"
  FAILURES=$((FAILURES + 1))
}

run_alert() {
  local status="$1" message="$2"
  [[ -n "${ALERT_CMD:-}" ]] || return 0
  if [[ "${DRY_RUN:-0}" == "1" ]]; then
    log "DRY_RUN=1: would send $status alert: $message"
    return 0
  fi
  log "==> Sending $status alert"
  if ! bash -c "$ALERT_CMD" _ "$status" "$message"; then
    warn "ALERT_CMD failed"
  fi
}

check_services() {
  local svc cid info state health
  for svc in "${SERVICES[@]}"; do
    cid=$("${COMPOSE[@]}" ps -q "$svc" 2>/dev/null || true)
    if [[ -z "$cid" ]]; then
      fail "service $svc: no container"
      continue
    fi
    info=$(docker inspect -f '{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$cid" 2>/dev/null || true)
    state="${info%%|*}"
    health="${info#*|}"
    if [[ -z "$info" || "$state" != "running" ]]; then
      fail "service $svc: state=${state:-unknown}"
      continue
    fi
    case "$health" in
      healthy|none) ok "service $svc: running (health=$health)" ;;
      starting) warn "service $svc: health=starting" ;;
      *) fail "service $svc: health=$health" ;;
    esac
  done
}

check_postgres() {
  if ! "${COMPOSE[@]}" exec -T postgres pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null 2>&1; then
    fail "postgres: pg_isready failed"
    return
  fi
  ok "postgres: accepting connections"

  local row conns max pct
  row=$("${COMPOSE[@]}" exec -T postgres psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc \
    "SELECT count(*) || '/' || current_setting('max_connections') FROM pg_stat_activity;" 2>/dev/null || true)
  conns="${row%%/*}"
  max="${row##*/}"
  if [[ ! "$conns" =~ ^[0-9]+$ || ! "$max" =~ ^[0-9]+$ || "$max" -le 0 ]]; then
    fail "postgres: could not read connection counts (${row:-empty})"
    return
  fi
  pct=$(( conns * 100 / max ))
  if (( pct >= PG_CONN_WARN_PCT )); then
    fail "postgres: connections ${conns}/${max} (${pct}%) >= ${PG_CONN_WARN_PCT}%"
  else
    ok "postgres: connections ${conns}/${max} (${pct}%)"
  fi
}

check_disks() {
  local path usage
  for path in "${DISK_PATHS_ARR[@]}"; do
    if [[ ! -e "$path" ]]; then
      fail "disk: path missing: $path"
      continue
    fi
    usage=$(df -P "$path" | awk 'NR==2 {gsub(/%/, "", $5); print $5}')
    if [[ ! "$usage" =~ ^[0-9]+$ ]]; then
      fail "disk: could not read usage for $path"
      continue
    fi
    if (( usage >= DISK_WARN_PCT )); then
      fail "disk: $path at ${usage}% >= ${DISK_WARN_PCT}%"
    else
      ok "disk: $path at ${usage}%"
    fi
  done
}

check_backup_age() {
  local -a dumps=()
  local latest now mtime age_hours
  mapfile -t dumps < <(ls -1t "$BACKUP_DIR"/"${POSTGRES_DB}"_*.dump 2>/dev/null || true)
  if (( ${#dumps[@]} == 0 )); then
    fail "backup: no dumps found in $BACKUP_DIR"
    return
  fi
  latest="${dumps[0]}"
  now=$(date +%s)
  mtime=$(stat -c %Y "$latest" 2>/dev/null || echo "$now")
  age_hours=$(( (now - mtime) / 3600 ))
  (( age_hours >= 0 )) || age_hours=0
  if (( BACKUP_MAX_AGE_HOURS > 0 && age_hours > BACKUP_MAX_AGE_HOURS )); then
    fail "backup: latest is ${age_hours}h old (> ${BACKUP_MAX_AGE_HOURS}h): $latest"
  else
    ok "backup: latest is ${age_hours}h old: $latest"
  fi
}

check_urls() {
  local label="$1" raw="$2"
  local -a urls=()
  read -r -a urls <<< "$raw" || true
  (( ${#urls[@]} > 0 )) || return 0
  local url code
  for url in "${urls[@]}"; do
    code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time "$URL_TIMEOUT_SECONDS" "$url" 2>/dev/null || true)
    if [[ "$code" == "200" ]]; then
      ok "$label URL: $url -> 200"
    else
      fail "$label URL: $url -> ${code:-error}"
    fi
  done
}

check_services
check_postgres
check_disks
check_backup_age
check_urls public "${PUBLIC_URLS:-}"
check_urls local "${LOCAL_URLS:-}"

if (( FAILURES > 0 )); then
  log "Monitoring found ${FAILURES} issue(s)"
  run_alert failure "monitoring failed on $(hostname): ${FAILURES} issue(s); see journalctl -u monitoring.service"
  if [[ "${DRY_RUN:-0}" == "1" ]]; then
    log "DRY_RUN=1: exiting 0 despite failures"
    exit 0
  fi
  exit 1
fi

log "Monitoring OK"
