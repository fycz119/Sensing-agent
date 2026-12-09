# Operations Runbook — Sensing Global Intelligence

All commands run from the repo root on the VPS unless noted.
`COMPOSE="docker compose"`.

## 1. Daily health checklist

```bash
docker compose ps                          # everything Up; postgres/redis/backend healthy
curl -s https://api.sensing.laizheli.cloud/readyz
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

## 5. Backup / restore drill (quarterly)

```bash
./scripts/backup.sh
./scripts/restore.sh backups/<latest>.dump   # restores into sensing_restore_<ts>
```

Verify row counts printed by the script. Cutover only during a maintenance
window, following the script's printed steps (stop apps → rename or repoint
→ `./scripts/deploy.sh` → health check). Keep the old database until the
cutover is verified.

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