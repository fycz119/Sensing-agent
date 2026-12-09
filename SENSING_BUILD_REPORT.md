# SENSING BUILD REPORT

**Project:** Sensing Global Intelligence — continuously operating, controlled-autonomy
global technology & startup intelligence platform.
**Date:** 2026-12-09 · **Repository:** github.com/fycz119/Sensing-agent · **Branch:** main

Everything below was built and executed as real software. Verification evidence is
cited per section; anything **not** verified is explicitly marked as pending.

---

## 1. Architecture implemented

Modular monolith with queue-separated workers (PART 3):

```
Caddy (auto-HTTPS, security headers, compression)
 ├─ Next.js 15 frontend (standalone build)
 └─ FastAPI backend ── PostgreSQL 16 + pgvector (prod) / SQLite (dev)
        │                Redis 7 (Celery broker, AOF, noeviction)
        ├─ worker-ingestion (queue: ingestion, concurrency 1)
        ├─ worker-research  (queue: research,  concurrency 1)
        └─ Celery Beat (17 scheduled jobs)
```

- **Dual-dialect persistence:** one SQLAlchemy 2.0 model layer runs on both
  SQLite (dev/test) and Postgres+pgvector (prod). `Uuid`, `JSON→JSONB` variant,
  `Vector(256)→JSON` variant, UTC-normalized datetimes (`app/db.py`).
- **Durable task state in Postgres, never solely in Redis:** `task_runs`
  (idempotency keys), `dead_letter_tasks` (replayable), transactional
  `outbox_events`, `scheduled_jobs`.
- **Honest degradation:** with no LLM keys every intelligence function runs a
  real rule-based algorithm and each record carries `method`/`provider`
  labels (`rules`, `feature-hashing-v1`, `template`, `extractive`). With keys,
  OpenAI-compatible / Anthropic providers are used under budget enforcement.

## 2. Modules implemented

| Area | Modules (`backend/app/`) |
|---|---|
| Core | `config`, `db`, `main` (app factory + bootstrap), `core/{logging,security,url_safety}` |
| Models | `models/` — 11 files, 51 tables |
| LLM | `llm/{provider,budget,embeddings}` |
| Sources | `sources/{base,rss,arxiv,github,hackernews,registry}` |
| Agents | `agents/{ingestion,intelligence,entities,dedup,clustering,scoring,research,trends,startups,opportunities,briefing,notifications,discovery,source_admin}` |
| Workers | `workers/{celery_app,tasks}` |
| API | `api/{auth,sources,content,research,intel,notifications,admin,dashboard,health,serialize}` + `schemas/api` |
| Migrations | `alembic/` (`0001_initial`, dialect-adaptive) |
| Frontend | `frontend/` — Next.js 15.5.29, React 19, Tailwind, 17 routes |
| Infra | `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `infrastructure/caddy/Caddyfile`, `scripts/{deploy,backup,restore}.sh` |

## 3. Information sources integrated

12 initial sources seeded (`sources/registry.py`), 4 categories — all four
**live-verified against the real internet** on 2026-12-09 (VM, `live_check.db`):

| Category | Source | Live result |
|---|---|---|
| Academic | arXiv CS (AI/CL/LG/CV/DC/SE/RO) | ✅ 50 papers |
| Code | GitHub Trending repositories | ✅ 41 repos |
| Community | Hacker News Top Stories | ✅ 39 stories |
| Industry blogs | Hugging Face, OpenAI, AWS, Cloudflare, TechCrunch ×2, IEEE Spectrum Robotics, Semiconductor Engineering (RSS) | ✅ 8/9 feeds, 317 articles |
| Industry blogs | Google Research Blog (RSS) | ⚠️ feed itself returns HTTP 503 (server-side); failure isolated, other sources unaffected |

**Total live corpus: 447 articles → 437 clustered events.** Ingestion is
idempotent (content-hash + URL dedup, per-article transactions, persistent
cursors with ETag/Last-Modified conditional GET).

## 4. Agent capabilities

- **Ingestion agent:** adapter contract (fetch/normalize/discover), bounded
  retries + exponential backoff, per-source fault isolation, cursors.
- **Intelligence engine:** taxonomy classification (keyword rules), entity
  extraction (gazetteer + regex), exact + semantic dedup, event clustering
  (256-d embeddings, cosine), multi-factor importance scoring.
- **Research agent:** 11-step resumable state machine (see §7).
- **Trend agent:** weekly snapshots with momentum/novelty metrics (live: 21 snapshots).
- **Startup intelligence agent:** funding/product/hiring signals (live: 25 signals).
- **Opportunity agent:** gap analysis from trends + signals (live: 11 opportunities).
- **Briefing agent:** daily global / daily AI / daily startup / weekly trends
  (all four generated live from the real corpus, template method labeled).
- **Notification agent:** in-app always; SMTP email when configured; outbox +
  delivery attempts + bounded retries.
- **Discovery agent:** proposes validated candidates as `PENDING_REVIEW` only —
  never auto-activates (admin approval gate).
- **Source admin:** state machine DISCOVERED→PENDING_REVIEW→APPROVED→ACTIVE
  (+REJECTED/PAUSED/DISABLED/ERROR), admin-only transitions, health monitoring
  with auto-pause on repeated failures.

## 5. Database schema

51 tables (+`alembic_version` = 52 in Postgres), grouped: users/preferences,
sources/candidates/credentials/cursors/runs, articles/embeddings/metadata/
versions/relations, events/entities/links/history, research jobs/runs/reports/
claims/evidence, agents runs/steps/permissions/budgets/audit, scheduling
task_runs/events/dead_letters/outbox/jobs, LLM providers/models/usage/costs,
briefings/notifications/deliveries/preferences, intelligence trends/startups/
opportunities. pgvector `vector(256)` columns for article embeddings and event
centroids; JSONB on Postgres. Single Alembic migration `0001_initial` verified
**up and down** on SQLite and **up** on real Postgres 14 + pgvector 0.8.0.

## 6. Scheduling configuration

Celery Beat, 17 jobs (`workers/celery_app.py`): RSS/HN every 30 min, GitHub
15 min, arXiv hourly, rescore 15 min, source health 6 h, important-event
research 2 h, outbox publish 60 s, delivery retries 30 min; daily 03:30 trends,
05:00 startup intel, 06:00/06:10/06:20 briefings, 02:00 discovery; Monday 04:00
opportunities, 07:00 weekly report. `task_acks_late`, prefetch 1, two queues,
concurrency 1 per worker; admin manual triggers restricted to an allowlist.

## 7. Research capabilities

11-step resumable pipeline persisted per step in `research_runs`: scope →
retrieve → dedup/rank → extract claims → classify evidence → cross-check →
synthesize → validate citations → render → store → notify. Evidence typed:
`original_claim / source_reported / independent / contradictory /
sensing_analysis / unverified_hypothesis`; paper self-reported benchmarks are
never labeled independently verified. Every citation is validated against the
articles table.

**Live proof (real corpus, no LLM key):** deep research job on "LLM inference
and speculative decoding" completed all steps; report with **20 references,
all resolving** (`all_references_resolve: true`), 21 claims, 20 evidence items,
extractive method honestly labeled. Failed runs are resumable without redoing
completed steps (regression-tested).

## 8. Frontend pages

Next.js 15.5.29 (upgraded from 15.1.6 to fix CVE-2025-66478), React 19,
Tailwind, dark mode, standalone output. **`next build` verified: 17 routes.**

Dashboard `/`, Discover `/discover`, Article detail `/discover/article/[id]`,
Event detail `/events/[id]`, Research `/research`, Topics `/topics`, Sources
`/sources`, Source approval `/sources/approval` (admin), Briefings `/briefings`,
Trends `/trends`, Startups `/startups`, Opportunities `/opportunities`,
Notifications `/notifications`, Settings `/settings`, Admin `/admin`, Login
`/login`. Live smoke test: frontend HTTP 200 against the real backend serving
the 447-article corpus.

## 9. Docker services

`docker-compose.yml` — 8 services, PART 16 memory ceilings (maxima, not
reservations): postgres 2 G (pgvector/pgvector:pg16, tuned buffers), redis
384 M (AOF + noeviction), backend 768 M, frontend 512 M, worker-ingestion
1.5 G, worker-research 1.5 G, beat 192 M, caddy 128 M. Only 80/tcp, 443/tcp,
443/udp published; DB/Redis/app ports internal. Healthchecks, `unless-stopped`
restart, json-file log rotation 10 MB × 3, persistent volumes (pgdata,
redisdata, beatdata, caddy_data/config). Caddy: automatic HTTPS + renewal,
zstd/gzip, HSTS/nosniff/DENY/referrer/permissions headers. `deploy.sh`
idempotent, refuses `CHANGE_ME` secrets, never destroys volumes. `backup.sh`:
pg_dump -Fc + PGDMP integrity check + SHA-256 + rotation (keep 14) + optional
off-site hook. `restore.sh`: **non-destructive**, always into a new database,
prints cutover procedure.

## 10. Test results

| Suite | Result |
|---|---|
| Backend pytest — SQLite | **109 passed** (76.9 s) |
| Backend pytest — real Postgres 14 + pgvector 0.8.0 | **109 passed** (100.6 s) |
| Alembic upgrade/downgrade | verified both dialects |
| Frontend `next build` | 17 routes, 0 errors |
| Live ingestion (4 categories) | 447 articles / 437 events, 11/12 sources healthy |
| Live API smoke | login, dashboard, research (20/20 citations valid), trends ×21, startups ×25, opportunities ×11, 4 briefings |
| Backup/restore drill (real PG) | dump 120 K, PGDMP + SHA-256 OK; restored 52 tables; row counts identical; **pgvector data md5 identical** (`bc1577…3130`) |
| Script syntax | `bash -n` clean on deploy/backup/restore |

Coverage: adapters, normalization, dedup, classification, entities, event
matching, scoring, budgets, ingestion idempotency, approval gate, fault
isolation, research resumability, trends/startups/opportunities, briefings,
notifications, discovery, API RBAC + tenant isolation, security (SSRF,
injection boundary, auth), worker idempotency/dead-letter/outbox, migrations.

## 11. Security controls

JWT auth (PBKDF2-SHA256 password hashes), RBAC admin/user, per-user data
isolation (`owner_id` scoping, regression-tested), admin-only source approval
and task triggers (allowlist), SSRF protection (public unicast addresses only,
regression-tested), prompt-injection content stored strictly as data (tested:
injected instructions never activate sources), credentials stored as env-var
*names* never values, secrets only in git-ignored `.env`, deploy refuses
placeholder secrets, security headers at the edge, no DB/Redis exposure.

## 12. Model costs

Budget enforcement before every LLM call: daily cap $5.0, per-task cap $1.0
(configurable); usage + cost recorded per call (`llm_usage`, `llm_cost_records`).
On exhaustion: rule-based fallback, labeled. LLM now runs on **Groq free tier
(`qwen/qwen3.8-27b`)** — actual spend still **$0.00** (free model); every record
carries its honest method label (`llm` vs `rules`). Remote APIs only — no local
models on the VPS (PART 16).

## 13. Deployment status

**DEPLOYED & LIVE on a Hostinger VPS (coexisting with an existing service).**

- ✅ Target: Hostinger KVM 2 (2 vCPU / 7.7 GB / 96 GB), Ubuntu 26.04.1,
  Docker 29.10.1 + Compose v5.8.1, IP `187.77.154.185` ( Kuala Lumpur ).
  SSH key `id_ed25519_hostinger` added via hPanel; alias `sensing-vps`.
- ✅ Public HTTPS (host Caddy terminates TLS, auto-cert):
  - Frontend `https://sensing.laizheli.cloud/` → 200
  - API `https://api.sensing.laizheli.cloud/healthz` → 200
  - DNS A records `sensing` / `api.sensing` → VPS added in Hostinger DNS.
- ✅ **Coexistence**: the VPS already ran `newsnow` (127.0.0.1:4444) behind a
  host Caddy serving `laizheli.cloud`. Sensing's bundled Caddy is disabled via
  `docker-compose.override.yml` (`profiles: [edge-disabled]`); backend/frontend
  bind loopback (8000/3000) and two site blocks were appended to the host
  Caddyfile. `laizheli.cloud` (newsnow) stays 200 — zero disruption.
- ✅ **Full test suite on real Postgres 16 + pgvector: 111 passed** (run inside
  the VPS backend image against a `sensing_test` database, incl. both numpy
  regression tests).
- ✅ **Live collection verified**: `collect_all` ingested real articles
  (Google Research / OpenAI / Hugging Face 100 each, arXiv 50, HN 48, GitHub
  Trending 43; 558+ articles after scheduled runs), clustered into events;
  7 sources healthy, 5 degraded (transient rate-limits). Beat runs periodic
  collection autonomously.
- ✅ Container acceptance: resource snapshot ~650 MB total across 7 containers
  (well under 7.7 GB), CPU near-idle; **restart recovery** passes (api/frontend
  200 after `compose restart`, data persisted, worker re-ready).
- ✅ All fixes committed + pushed to GitHub `main` (latest `66a3079`); VPS
  pulled and rebuilt. Production bugs found & fixed during deployment:
  requirements.txt line-merge, Celery task imports, deploy health-check race,
  pgvector numpy truth-value ambiguity, and numpy float32 JSON serialization.

## 14. Outstanding credentials

| Credential | Needed for | Status |
|---|---|---|
| VPS SSH + DNS A records | public deployment, container acceptance | ✅ resolved — Hostinger VPS, key added, DNS live, deployed |
| LLM API key (OpenAI-compatible or Anthropic) | model-grade classification/research/briefings | ✅ resolved — Groq free tier, `qwen/qwen3.8-27b` via OpenAI-compatible endpoint; classification verified model-grade ($0) |
| Remote embedding API key | production-grade semantic dedup/clustering | not provided (feature-hashing active) |
| GitHub token | 5000 req/h instead of anonymous 60 req/h | not provided |
| SMTP host/user/password | email notifications | not provided (in-app works) |
| Tier-2/3 source APIs (e.g. Crunchbase, Product Hunt) | extended source coverage | not provided |
| Git push credential | pushing final commits from VM | ✅ resolved — relayed via Windows workstation SSH key; `main` pushed |

## 15. Known limitations

1. Feature-hashing embeddings (256-d) are deterministic and dev-grade; semantic
   quality below real embedding models — swap via `SENSING_EMBEDDING_PROVIDER`.
2. Rule-based entity extraction uses a gazetteer + regex; unknown entities missed.
3. Google Research Blog RSS currently 503 server-side; source auto-health will
   keep retrying/pausing per policy.
4. GitHub trending collected anonymously (60 req/h ceiling).
5. Container resource behavior measured on the VPS: ~650 MB total, near-idle
   CPU at current corpus size; headroom remains for growth.
6. SQLite dev mode is single-writer (WAL + 30 s busy timeout mitigate); prod
   uses Postgres.
7. Briefings/reports without LLM keys are extractive/template — useful but not
   analytical prose.

## 16. Next development priorities

1. ~~Deploy to VPS~~ **done** (coexisting deployment live). Remaining: an
   off-site backup/restore drill on the VPS (`pg_dump` + `OFFSITE_CMD`).
2. ~~Add LLM keys~~ **done** (Groq free `qwen/qwen3.8-27b`); 60 articles
   re-classified to model-grade, new ingestion uses the model automatically.
   Remaining: finish re-classifying the older corpus; add an embedding API key
   (needs a 256→768 vector migration + re-embed) for neural semantic clustering.
3. GitHub token; verify Tier-2 source candidates through the approval flow.
4. Monitoring/alerting (health endpoint scraping, dead-letter alert, disk
   alerts) and off-site backup cron (`OFFSITE_CMD` + rclone).
5. Expand sources (approved candidates), tune clustering thresholds against
   the growing corpus, add evaluation sets for classification/entities.