# Operations Runbook — Sensing Global Intelligence

All commands run from the repo root on the VPS unless noted.
`COMPOSE="docker compose"`.

## 1. Daily health checklist

```bash
docker compose ps                          # everything Up; postgres/redis/backend healthy
curl -s https://api.sensing.laizheli.cloud/readyz
./scripts/check-public-api.sh              # overview + six public endpoints return 200
./scripts/verify-backup.sh                 # latest dump: age, size, sha256, pg_restore -l
docker stats --no-stream                   # memory vs limits (DEPLOYMENT.md §5)
df -h                                      # disk: pgdata volume + backups
```

In the UI (admin): **Admin → task runs** for failures, **Sources** for
`ERROR`/`PAUSED` states, **Notifications** for delivery failures.

## 2. Logs

```bash
docker compose logs -f --tail=100 backend
docker compose logs -f --tail=100 worker-ingestion worker-research beat
```

Logs rotate at 10 MB × 3 per container. Application logs are structured JSON
with `task_run_id` / `source_id` fields for correlation.

## 3. Common incidents

### 3.1 A source keeps failing
1. Sources page → inspect `health_status`, `failure_count` and the latest
   `source_runs` record (status / error). The health job auto-pauses sources
   after repeated failures (they never block other sources).
2. Fix cause (URL dead → edit or disable; 401/403 → credential; 429 → raise
   interval). Re-activate from the source detail page (admin only).
3. Manual retry: Admin → trigger `sensing.collect_source` with the source id.

### 3.2 Failed background tasks / dead letters
1. Admin → task runs: filter `status=failed`. Every failure is recorded with
   error text and attempt count (retries are bounded, exponential backoff).
2. Replay a dead letter: Admin → dead letters → replay (creates a new
   idempotent run; duplicates are suppressed by idempotency keys).
3. If a whole queue is stuck: `docker compose restart worker-ingestion`
   (or `worker-research`). `task_acks_late` + DB-backed state make restarts
   safe; in-flight tasks are re-delivered.

### 3.3 Research run stuck or failed mid-way
Research is an 11-step resumable state machine persisted in `research_runs`.
Open the run in the Research page → **Resume**: only the failed/remaining
steps re-execute; completed steps are never redone. No manual DB surgery.

### 3.4 LLM budget exhausted
- Daily budget (`SENSING_DAILY_LLM_BUDGET_USD`, default $5) and per-task cap
  ($1) are enforced before every call; on exhaustion the engines fall back to
  rule-based methods and records are labeled `method=rule-based`.
- Check spend: Admin → LLM costs. Raise budgets in `.env` only deliberately,
  then `docker compose up -d backend worker-research`.

### 3.5 Redis down / restarted
- Broker outage: workers reconnect automatically; beat keeps schedule state
  on its volume. Durable task state is in Postgres, so nothing is lost.
- If Redis AOF is corrupted: `docker compose stop redis`, move
  `redisdata` volume aside (do not delete), start fresh, then replay any
  missing periodic jobs via Admin triggers. Verify `task_runs` for gaps.

### 3.6 Postgres down / connection exhaustion
```bash
docker compose logs --tail=200 postgres
docker compose exec postgres psql -U sensing -d sensing -c "SELECT count(*) FROM pg_stat_activity;"
```
`max_connections=60`; app pools are small (5+5 per process). If OOM-killed,
check `docker stats` and lower `shared_buffers` before raising the limit.

### 3.7 Disk pressure
1. `du -sh backups/` — rotate aggressively (`BACKUP_KEEP=7`) after verifying
   off-site copies exist.
2. `docker system df` — reclaim build cache: `docker builder prune` (safe).
   **Never** run `docker volume prune` / `down -v` on this host.
3. Postgres bloat: `VACUUM (ANALYZE)` during low traffic.

### 3.8 TLS / domain problems
```bash
docker compose logs --tail=100 caddy
```
Caddy renews automatically. Failures are almost always DNS (A record changed)
or port 80 blocked (needed for HTTP-01). Fix DNS/firewall; Caddy retries.

## 4. Restart procedures

```bash
docker compose restart backend             # API only, zero data risk
docker compose restart worker-ingestion worker-research beat
docker compose up -d                       # reconcile after .env changes
```

Full host reboot: services come back via `restart: unless-stopped`; run the
§1 checklist afterwards. Acceptance-tested behavior: workers resume from
DB state, beat re-fires schedules, no duplicate ingestion (idempotency keys).

## 5. Backup, verification, restore & monitoring

### 5.1 What is backed up

- **Default**: one logical PostgreSQL dump (`pg_dump -Fc`) per run, with a
  `PGDMP` magic check, `pg_restore -l` readability check, SHA-256 sidecar and
  rotation. Default behaviour is unchanged: no extra files unless configured.
- **Optional files**: set `EXTRA_PATHS` to space-separated files/directories
  (for example `/opt/newsnow-data /opt/Sensing-agent/infrastructure`). Each
  run also writes `<db>_<timestamp>_extra.tar.gz` plus SHA-256 and validates
  it with `tar -tzf`.
- `.env`, `*.pem`, `*.key`, `id_rsa*`, `id_ed25519*` and `secrets` paths are
  **excluded by default**. If you must include them, set
  `EXTRA_INCLUDE_SECRETS=1` and encrypt the archive and keep it offline; do
  not put secrets in Git or in an unencrypted off-site bucket.
- `BACKUP_DIR` defaults to `./backups` (git-ignored). Backups are never
  committed.

### 5.2 Scheduling (systemd, recommended)

```bash
sudo install -m 0644 ops/backup.service ops/backup.timer /etc/systemd/system/
sudo install -m 0600 ops/sensing-ops.env.example /etc/sensing-ops.env
sudoedit /etc/sensing-ops.env          # BACKUP_DIR, BACKUP_KEEP, OFFSITE_CMD, ALERT_CMD, EXTRA_PATHS
sudo systemctl daemon-reload
sudo systemctl enable --now backup.timer
systemctl list-timers backup.timer
journalctl -u backup.service -n 100 --no-pager
```

The timer runs nightly at 03:15 server time (the production VPS is UTC),
with `Persistent=true` (catch up after downtime) and a 30-minute randomized
delay. `BACKUP_KEEP` defaults to 14; keep 14–30 copies. The script uses
`flock`, checks free space (`BACKUP_MIN_FREE_MB`, default 1024 MB), logs to
`$BACKUP_DIR/backup.log` and journald, and exits non-zero on failure.

Cron equivalent (non-systemd hosts): see `ops/crontab.example` or:

```cron
# In cron files, % must be escaped as \% (it otherwise means newline).
15 3 * * * root cd /opt/Sensing-agent && sleep $((RANDOM \% 1800)) && ./scripts/backup.sh 2>&1 | logger -t sensing-backup
*/5 * * * * root cd /opt/Sensing-agent && ./ops/monitoring.sh 2>&1 | logger -t sensing-monitoring
```

### 5.3 Verification

```bash
./scripts/verify-backup.sh                       # newest dump + age check (26h default)
BACKUP_MAX_AGE_HOURS=0 ./scripts/verify-backup.sh backups/<file>.dump
ALLOW_STALE=1 ./scripts/verify-backup.sh         # report age without failing
DRILL=1 ./scripts/verify-backup.sh               # restore drill into a temporary DB
DRILL=1 DRILL_KEEP=1 ./scripts/verify-backup.sh  # keep the temporary DB for inspection
```

`verify-backup.sh` checks SHA-256, `PGDMP`, `pg_restore -l`, prints
`backup=`, `size_bytes=`, `age_hours=` and per-check results, and exits
non-zero on failure. `DRILL=1` creates a uniquely named
`sensing_verify_<timestamp>_<pid>` database, restores into it, checks the
`vector` extension and row counts for core tables, then drops it. It never
restores over the production database. If a drill is interrupted, find and
drop leftovers manually:

```bash
docker compose exec -T postgres psql -U sensing -d postgres \
  -c "SELECT datname FROM pg_database WHERE datname LIKE 'sensing_verify_%';"
# DROP DATABASE "<name>";  -- only after confirming it is a drill database
```

### 5.4 Off-site copies

Set `OFFSITE_CMD` to a command (run via `bash -c`) that receives each
artifact path as `$1` (the dump and, when enabled, the extra archive):

```bash
OFFSITE_CMD='rclone copy "$1" remote:sensing-backups/' ./scripts/backup.sh
```

Rotation happens **after** off-site copies succeed, so a failed off-site run
keeps the old local backups. Keep at least one copy off the VPS; test a
restore from the off-site copy quarterly. Use provider-side encryption or
`rclone crypt`/`age` if archives contain anything sensitive.

### 5.5 RPO / RTO

- Database and optional files: **RPO ≤ 24 hours** with the nightly timer;
  **RTO ≤ 2 hours** for a verified restore and manual cutover.
- Redis is a broker/cache and is not backed up; durable task state is in
  Postgres. The beat schedule volume is also not part of the DB dump.
- If a tighter RPO is required, run the backup timer more often (for example
  every 6 hours) or add PostgreSQL WAL archiving. WAL archiving is **not**
  implemented in this repo; do not claim a shorter RPO without it.

### 5.6 Monitoring and alerts

```bash
sudo install -m 0644 ops/monitoring.service ops/monitoring.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now monitoring.timer
journalctl -u monitoring.service -n 100 --no-pager
DRY_RUN=1 ./ops/monitoring.sh            # run checks without sending alerts
```

`monitoring.sh` is read-only and checks:

- docker compose container state/health for `MONITOR_SERVICES` (default:
  postgres, redis, backend, frontend, both workers, beat);
- PostgreSQL `pg_isready` and connection usage vs `max_connections`;
- disk usage for `DISK_PATHS` (default `/`);
- newest dump age vs `BACKUP_MAX_AGE_HOURS` (default 26);
- optional `PUBLIC_URLS` / `LOCAL_URLS` (empty by default; only configured
  URLs are checked, no internal scanning). If you use the containerized
  Caddy instead of host Caddy, add `caddy` to `MONITOR_SERVICES`.

It exits non-zero on failure and calls `ALERT_CMD` with status and message
when configured. Example alert command:

```bash
ALERT_CMD='logger -t sensing-alert "$1: $2"'
```

Use an external monitor (UptimeRobot, healthchecks.io, etc.) for
`https://laizheli.cloud/`, `/sensing`, the Sensing frontend and
`/api/public/overview`. Host-local monitoring cannot alert you if the host or
its network is down; use the external monitor as the dead-man's switch and
this script for container/DB/disk/backup-age detail.

### 5.7 Restore drill (quarterly) and full restore

Quarterly: run `DRILL=1 ./scripts/verify-backup.sh`, record the date, dump
name, row counts and result. This proves the backup is restorable without
touching production.

Full restore/cutover only during a maintenance window:

```bash
./scripts/restore.sh backups/<latest>.dump   # restores into sensing_restore_<ts>
```

Verify row counts printed by the script, then follow its printed steps (stop
apps → rename or repoint → `./scripts/deploy.sh` → health check). Keep the old
database until the cutover is verified, then drop it manually.

### 5.8 Rollback

- Backup/monitoring code: `git revert <commit>` (or check out the previous
  `scripts/backup.sh` / `ops/` files) and redeploy from Git.
- Scheduled jobs: `sudo systemctl disable --now backup.timer monitoring.timer`,
  then remove `/etc/systemd/system/{backup,monitoring}.{service,timer}` and
  `sudo systemctl daemon-reload`. For cron, remove the lines from
  `/etc/cron.d/sensing-ops` or root's crontab.
- Bad configuration: unset `ALERT_CMD`/`OFFSITE_CMD` or restore the previous
  `/etc/sensing-ops.env`; the next timer run uses it.
- Bad backup: old dumps are retained until rotation, and rotation only runs
  after off-site success. Restore the previous known-good dump with
  `restore.sh`; never delete the current database or volume.
- Host Caddy changes: see DEPLOYMENT.md §10 for the backup/validate/reload
  rollback sequence.

## 6. Manual job triggers (admin UI or API)

Allowlisted tasks: `sensing.collect_all`, `sensing.rescore_events`,
`sensing.compute_trends`, `sensing.startup_intelligence`,
`sensing.opportunity_analysis`, `sensing.discover_sources`,
`sensing.publish_outbox`, `sensing.source_health`,
`sensing.important_event_research`, `sensing.retry_deliveries`.

```bash
curl -X POST https://api.sensing.laizheli.cloud/api/admin/trigger/sensing.collect_all \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: application/json' -d '{}'
```

## 7. Security reminders

- Source approval is admin-only; discovered candidates never auto-activate.
- All outbound fetches pass SSRF validation (public unicast addresses only).
- Secrets live in `.env` (git-ignored). Rotate `SENSING_JWT_SECRET` by
  updating `.env` and restarting backend (all sessions re-login).
- Prompt-injection content from sources is stored as data and never executed
  as instructions; regression tests cover this boundary.