# Deployment Guide — Sensing Global Intelligence

Target: Ubuntu 22.04+ VPS, 2 vCPU / 8 GB RAM, Docker Engine + compose plugin.
Domains: `sensing.laizheli.cloud` (frontend), `api.sensing.laizheli.cloud` (API).

> Status note: the compose/Caddy configuration in this repo is complete and
> syntax-validated, but **container-level deployment has not been executed
> yet** — it requires the target VPS (SSH + DNS credentials not yet provided).
> Follow this guide on the VPS; nothing here has been verified against a live
> public deployment.

## 1. Prerequisites

1. DNS A records for both domains pointing at the VPS public IP (Caddy needs
   this before it can issue Let's Encrypt certificates).
2. Docker Engine ≥ 24 with the `docker compose` plugin:
   ```bash
   curl -fsSL https://get.docker.com | sh
   ```
3. Firewall: allow only 22/tcp (SSH), 80/tcp, 443/tcp, 443/udp.
   ```bash
   sudo ufw allow 22/tcp && sudo ufw allow 80/tcp && sudo ufw allow 443
   sudo ufw enable
   ```
   Postgres 5432, Redis 6379 and app ports are **never published** — they are
   reachable only inside the compose network.

## 2. Configure

```bash
git clone https://github.com/fycz119/Sensing-agent.git && cd Sensing-agent
cp .env.example .env
```

Edit `.env` and replace every `CHANGE_ME`:

- `POSTGRES_PASSWORD` — strong random password.
- `SENSING_JWT_SECRET` — long random string (`openssl rand -hex 32`).
- `SENSING_ADMIN_EMAIL` / `SENSING_ADMIN_PASSWORD` — bootstrap admin.
- Optional: LLM API keys, `SENSING_GITHUB_TOKEN` (raises GitHub rate limit
  from 60 to 5000 req/h), SMTP settings. Without LLM keys the platform runs
  its rule-based fallbacks and labels every record accordingly.

`deploy.sh` refuses to run while any `CHANGE_ME` placeholder remains.

## 3. Deploy

```bash
./scripts/deploy.sh
```

The script is idempotent and non-destructive:

1. builds images;
2. starts `postgres` + `redis` and waits for health;
3. runs `alembic upgrade head` (creates the `vector` extension on Postgres);
4. starts backend, frontend, both workers, beat and Caddy;
5. prints service status and an internal API health check.

Re-running it after a code update rebuilds and restarts only what changed.
It never runs `docker compose down -v` or any volume-destroying command.

First startup bootstraps the admin user and the 12 initial sources
(arXiv, GitHub Trending, Hacker News + 9 RSS feeds). New discovered sources
stay `PENDING_REVIEW` until an admin approves them in **Sources → Approval**.

## 4. Verify

```bash
docker compose ps                      # all services Up / healthy
curl -s https://api.sensing.laizheli.cloud/healthz
curl -s https://api.sensing.laizheli.cloud/readyz
./scripts/check-public-api.sh          # overview + six public endpoints return 200
./scripts/verify-backup.sh             # latest backup age/size/integrity
```

Log in at `https://sensing.laizheli.cloud` with the bootstrap admin, open
Admin → trigger `sensing.collect_all` and confirm articles appear in Discover.

## 5. Resource limits (PART 16)

Ceilings configured in `docker-compose.yml` (not reservations):

| Service | Limit |
|---|---|
| postgres | 2 GB |
| redis | 384 MB (broker: `noeviction` + AOF) |
| backend | 768 MB |
| frontend | 512 MB |
| worker-ingestion | 1.5 GB (concurrency 1) |
| worker-research | 1.5 GB (concurrency 1) |
| beat | 192 MB |
| caddy | 128 MB |

Sum of ceilings ≈ 7 GB; actual usage is far lower because limits are maxima.
Monitor with `docker stats`. Under pressure: reduce research concurrency
first, pause low-priority analysis, protect ingestion + database.

No local LLM/embedding models run on the VPS — remote APIs only (or the
built-in lightweight feature-hashing embedder).

## 6. Backups, verification and monitoring

```bash
./scripts/backup.sh                    # dumps to ./backups, keeps newest 14
./scripts/verify-backup.sh             # age, size, PGDMP, sha256, pg_restore -l
DRILL=1 ./scripts/verify-backup.sh     # non-destructive restore drill
```

- Custom-format `pg_dump` (compressed), `PGDMP` magic check,
  `pg_restore -l` readability check, SHA-256 sidecar, rotation by
  `BACKUP_KEEP`/`KEEP` (default 14; keep 14–30), `flock` against concurrent
  runs, free-space pre-check (`BACKUP_MIN_FREE_MB`) and non-zero exit on
  failure.
- Optional `EXTRA_PATHS` (space-separated files/dirs) adds a validated
  `*_extra.tar.gz`. `.env`/`*.pem`/`*.key`/secret paths are excluded by
  default; `EXTRA_INCLUDE_SECRETS=1` is only for encrypted/offline archives.
- **Off-site**: `OFFSITE_CMD` receives each artifact path as `$1`, e.g. with
  rclone configured against S3/B2:
  ```bash
  OFFSITE_CMD='rclone copy "$1" remote:sensing-backups/' ./scripts/backup.sh
  ```
  Keep at least one copy off the VPS. Test off-site restores quarterly.
- **Alerts**: optional `ALERT_CMD` receives status (`success`/`failure`) and
  message as `$1`/`$2`. Do not hard-code webhook secrets in Git; put them in
  `/etc/sensing-ops.env` (mode 0600).
- **Schedule**: install `ops/backup.service` + `ops/backup.timer`
  (nightly, `Persistent=true`, randomized delay) and
  `ops/monitoring.service` + `ops/monitoring.timer` (every 5 minutes). See
  RUNBOOK §5 for the exact install commands, cron equivalent
  (`ops/crontab.example`), RPO/RTO, drill and rollback procedures.

## 7. Restore (non-destructive)

```bash
./scripts/restore.sh backups/sensing_YYYYmmdd_HHMMSS.dump
```

Always restores into a **new** database `sensing_restore_<timestamp>` and
prints row counts plus a manual cutover procedure. Production data is never
overwritten automatically. See the script output and RUNBOOK for cutover.

## 8. Logs & restarts

- All containers: `json-file` driver, 10 MB × 3 files rotation.
- Restart policy `unless-stopped` everywhere; durable task state lives in
  Postgres (`task_runs`, dead letters, outbox), so worker restarts resume
  safely and Redis loss never loses complete task records.

## 9. Updating

```bash
git pull && ./scripts/deploy.sh
```

Migrations run automatically; schema changes are additive. Take a backup
before major upgrades: `./scripts/backup.sh`.

> Note: `CREATE EXTENSION vector` requires a superuser on PostgreSQL ≤ 16.
> The compose `POSTGRES_USER` is a superuser inside the official image, so
> this works out of the box. On managed databases (RDS etc.), pre-create the
> extension with an admin role before the first migration.

## 10. Host Caddy allowlist for the public read-only API

The production edge is the **host Caddy** (`/etc/caddy/Caddyfile`), not the
containerized Caddy in `infrastructure/caddy/Caddyfile`. The repository's
containerized Caddyfile is intentionally left unchanged; this section only
documents the host configuration needed for the `/sensing` bridge page.

Allow only `overview` plus the six read-only content endpoints
(`briefings`, `events`, `trends`, `startups`, `opportunities`, `research`).
Do not expose `/api/admin`, `/api/auth`, `/docs`, `/openapi.json`, `/redoc`
or arbitrary `/api/public/*` paths.

Merge the following handle blocks into the existing
`api.sensing.laizheli.cloud` site, keeping its TLS/header directives. Caddy
evaluates `handle` blocks in order, so the seven public proxies must come
before the `/api/public/*` 404. This host is a read-only public API edge:
everything else (admin/auth/docs/health/unknown paths) intentionally returns
404. Use `127.0.0.1:8000` directly or a separate internal hostname for health
/admin checks.

```caddyfile
api.sensing.laizheli.cloud {
    encode zstd gzip
    # keep the existing Strict-Transport-Security / nosniff / frame-options headers

    handle /api/public/overview* {
        reverse_proxy 127.0.0.1:8000
    }
    handle /api/public/briefings* {
        reverse_proxy 127.0.0.1:8000
    }
    handle /api/public/events* {
        reverse_proxy 127.0.0.1:8000
    }
    handle /api/public/trends* {
        reverse_proxy 127.0.0.1:8000
    }
    handle /api/public/startups* {
        reverse_proxy 127.0.0.1:8000
    }
    handle /api/public/opportunities* {
        reverse_proxy 127.0.0.1:8000
    }
    handle /api/public/research* {
        reverse_proxy 127.0.0.1:8000
    }

    handle /docs {
        respond 404
    }
    handle /docs/* {
        respond 404
    }
    handle /redoc {
        respond 404
    }
    handle /redoc/* {
        respond 404
    }
    handle /openapi.json {
        respond 404
    }
    handle /api/public/* {
        respond 404
    }

    # Read-only public edge: do not add a broad proxy fallback here.
    handle {
        respond 404
    }
}
```

This catch-all 404 is intentional. Do not expose `/api/admin`, `/api/auth`,
`/healthz`, `/readyz` or future routes through this hostname; use localhost or
a separate internal service for those checks. The `/sensing` bridge page uses
`laizheli.cloud/api/sensing/*`, not this host, so it remains available.

Apply with a backup and validation step:

```bash
sudo cp /etc/caddy/Caddyfile "/etc/caddy/Caddyfile.bak.$(date -u +%Y%m%dT%H%M%SZ)"
sudoedit /etc/caddy/Caddyfile
sudo caddy validate --config /etc/caddy/Caddyfile
# On this VPS Caddy is managed outside systemd; use the admin API reload:
sudo caddy reload --config /etc/caddy/Caddyfile
# If your installation runs Caddy as a systemd unit instead:
# sudo systemctl reload caddy
```

Verify the edge allowlist and the 404 fallback:

```bash
./scripts/check-public-api.sh
PUBLIC_BASE=https://api.sensing.laizheli.cloud ./scripts/check-public-api.sh
curl -s -o /dev/null -w '%{http_code}\n' https://api.sensing.laizheli.cloud/docs          # 404
curl -s -o /dev/null -w '%{http_code}\n' https://api.sensing.laizheli.cloud/openapi.json  # 404
curl -s -o /dev/null -w '%{http_code}\n' https://api.sensing.laizheli.cloud/api/admin     # 404
curl -s -o /dev/null -w '%{http_code}\n' https://api.sensing.laizheli.cloud/api/auth      # 404
curl -s -o /dev/null -w '%{http_code}\n' https://api.sensing.laizheli.cloud/healthz       # 404 on public edge
curl -s -o /dev/null -w '%{http_code}\n' https://api.sensing.laizheli.cloud/api/public/evil # 404
```

Rollback:

```bash
sudo cp /etc/caddy/Caddyfile.bak.<timestamp> /etc/caddy/Caddyfile
sudo caddy validate --config /etc/caddy/Caddyfile
sudo caddy reload --config /etc/caddy/Caddyfile
```

If validation fails, do **not** reload; restore the backup first. The
containerized Caddyfile in this repo is not part of this host-edge change.
