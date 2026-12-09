# Implementation Checklist & Follow-up Plan

Last updated: 2026-12-09 (final build state; work executed on the cloud VM at
`/home/user/Doubao/chats/38459350902136322/Sensing-agent`).
Final deliverable report: **`SENSING_BUILD_REPORT.md`** (repo root).

## Phase status

### Phase 0 — Repository & Infrastructure ✅
- [x] Repository inspection (only LICENSE + MASTER_PROMPT.md existed)
- [x] Project structure (backend / frontend / infrastructure / scripts / docs)
- [x] Architecture document (`docs/ARCHITECTURE.md`)
- [x] FastAPI app factory + structured JSON logging + healthz/readyz
- [x] SQLAlchemy 2.x models — 51 tables, 9 domains + intelligence outputs
- [x] Alembic migrations (upgrade/downgrade on SQLite; upgrade verified on real
      Postgres 14 + pgvector 0.8.0 installed on the VM)
- [x] Celery app + Beat schedule + two queues (ingestion / research)
- [x] Environment management (`.env.example`, pydantic-settings, no committed secrets)
- [x] Smoke tests
- [x] docker-compose.yml / Dockerfiles / Caddyfile (delivered with Phase 7)

### Phase 1 — Source Registry & Ingestion ✅
- [x] Source / candidate / policy / cursor / run models
- [x] Admin-only approval workflow with valid-transition enforcement + audit log
- [x] RSS, arXiv, GitHub, Hacker News adapters (official APIs/feeds only)
- [x] Incremental cursors (timestamp / ETag / Last-Modified / max-item-id)
- [x] Idempotent ingestion (unique constraints + exact dedup)
- [x] Retries, exponential backoff, rate limits, timeouts
- [x] Per-source failure isolation; ERROR state after 5 consecutive failures
- [x] **Live verification COMPLETE (all 4 categories):** arXiv 50 papers,
      GitHub 41 repos, Hacker News 39 stories, RSS 8/9 feeds 317 articles
      → **447 articles / 437 events** in `live_check.db`.
      Google Research Blog feed returns HTTP 503 server-side; failure isolated.

### Phase 2 — Intelligence Engine ✅
- [x] Normalization (canonical URL, content hash, excerpts only)
- [x] Exact + semantic dedup with stored decisions
- [x] Hierarchical taxonomy classification (rules + optional LLM, method recorded)
- [x] Entity extraction + alias resolution
- [x] Embeddings (remote or local feature-hashing; provider recorded)
- [x] Multi-signal event clustering + confidence/rationale + verification status
- [x] Explainable importance scoring (components + weights + reasons)
- [x] Manual event merge / split (admin API)

### Phase 3 — Research Agent ✅
- [x] Resumable 11-step persisted state machine (failed step never re-runs completed steps)
- [x] Quick / deep / event / scheduled modes
- [x] Evidence model with independence typing; author benchmarks never marked verified
- [x] Contradiction detection; claim extraction + claim-evidence links
- [x] 12-section report; reference validation against stored articles
- [x] Cost tracking + per-job budget; Markdown export endpoint
- [x] SSRF-guarded external evidence fetch; injection treated as data
- [x] **Live proof:** deep research job on the real corpus completed; 20/20
      references validated, 21 claims, 20 evidence items (extractive, labeled)

### Phase 4 — Trend & Startup Intelligence ✅
- [x] Baseline/z-score trend classification; single-source spike discrimination
- [x] Startup funding/launch/acquisition detection (explicit amounts only)
- [x] Opportunity generation (unvalidated, evidence-linked, validation experiments)
- [x] Live run: 21 trend snapshots, 25 startup signals, 11 opportunities

### Phase 5 — Briefings & Notifications ✅
- [x] Daily global / AI / startup briefings + weekly trend report (idempotent, data cutoff)
- [x] Event-triggered research via outbox; scheduled research task
- [x] Email channel (opt-in + SMTP), in-app notifications, dedup, delivery history, retries
- [x] Discovery agent: verified candidates → PENDING_REVIEW only
- [x] Live run: all 4 briefing types generated from the real corpus (template method labeled)

### Phase 6 — Frontend ✅
- [x] Next.js + TS + Tailwind scaffold; API client + auth; dark/light shell; login page
- [x] npm install completed; **Next.js upgraded 15.1.6 → 15.5.29** (CVE-2025-66478 fix)
- [x] All 14 pages: Dashboard, Discover (+article detail), Event Detail, Research
      Workspace, Topics, Sources, Source Approval, Briefings, Weekly Trends,
      Startup Radar, Opportunity Radar, Notifications, Settings, Admin
- [x] `next build` passes (17 routes); live smoke against real backend (HTTP 200,
      dashboard serving the 447-article corpus)

### Phase 7 — Production Hardening ✅ (deployed live on Hostinger VPS)
- [x] AuthN/AuthZ, RBAC, tenant isolation, security tests
- [x] Secret hygiene test (no keys committed)
- [x] docker-compose.yml (8 services, PART 16 memory ceilings, only 80/443 exposed)
- [x] backend/frontend Dockerfiles (non-root, standalone Next build, layer caching)
- [x] Caddyfile (auto-HTTPS, security headers, zstd/gzip)
- [x] scripts/deploy.sh (idempotent, refuses placeholders), backup.sh (rotation +
      integrity + off-site hook), restore.sh (non-destructive, new-DB restore)
- [x] docs/DEPLOYMENT.md, docs/RUNBOOK.md
- [x] **Backup/restore drill on real Postgres:** dump → PGDMP/SHA-256 checks →
      restore into new DB → 52 tables, row counts identical, pgvector md5 identical
- [x] **111 tests pass on BOTH SQLite and real Postgres 16 + pgvector** (Postgres
      run inside the VPS backend image; includes 2 numpy/pgvector regression tests)
- [x] SENSING_BUILD_REPORT.md (final deliverable)
- [x] VPS deployment — DONE: Hostinger KVM 2, coexisting with newsnow; public
      HTTPS `sensing.laizheli.cloud` + `api.sensing.laizheli.cloud` (200);
      SSH key added via hPanel, DNS A records live; `docker-compose.coexist.yml`
      example committed for reproducibility
- [x] Container-level acceptance (PART 18 #12/#13) — DONE on VPS: ~650 MB total
      across 7 containers, restart recovery passes (data persisted, services 200)
- [x] Live collection verified — 558+ real articles ingested & clustered, 7
      sources healthy; beat runs periodic collection autonomously
- [x] Push final commits — GitHub `main` at `66a3079`; VPS pulled & rebuilt.

## Immediate next steps (in order)

1. ~~Deploy to VPS + container acceptance~~ DONE. Remaining: off-site backup/restore
   drill on the VPS (`pg_dump` + `OFFSITE_CMD` + rclone).
2. Add LLM + embedding API keys; re-run intelligence; compare rule vs model quality.
3. GitHub token; approve discovered Tier-2 candidates via the admin flow.
4. Off-site backup cron (`OFFSITE_CMD` + rclone), monitoring/alerting.

## Outstanding credentials / external requirements

| Requirement | Status | Impact |
|---|---|---|
| GitHub push access from cloud VM | ✅ resolved via Windows workstation SSH key relay | `main` pushed to `12757ea`; VM still pulls anonymously |
| LLM API key (OpenAI-compatible or Anthropic) | ✅ resolved — Groq free `qwen/qwen3.8-27b` | Model-grade classification live ($0); 60 articles upgraded, new ingestion uses model |
| Remote embedding API key | ❌ not provided | Feature-hashing embeddings (dev-grade) active |
| SMTP credentials | ❌ not provided | Email delivery skipped honestly; in-app notifications work |
| GitHub token (optional) | ❌ | Anonymous rate limits apply (60 req/h); adapter still functional |
| VPS SSH access + DNS for laizheli.cloud | ✅ resolved | Hostinger VPS deployed live (coexisting); public HTTPS 200 |
| Product Hunt / YouTube / Reddit / X APIs | ❌ Tier 2/3 | Interfaces documented; not integrated (restricted/licensed) |

## Known limitations

- Local feature-hashing embeddings are weaker than neural embeddings; semantic
  dedup/clustering quality improves materially once an embedding API is set.
- SQLite dev mode computes cosine in Python (fine for tests; production uses pgvector).
- SQLite dev mode is single-writer; WAL + 30 s busy timeout added for concurrent
  dev processes. Production uses Postgres.
- PDF export of reports is via browser print (Markdown export is native).
- Container-level acceptance (12–13) verified on the Hostinger VPS (~650 MB total,
  restart recovery passes). Criterion 14 (backup/restore) verified on real
  Postgres; an off-site VPS restore drill remains as a follow-up.
- HN adapter stores discussion links + titles only (API provides no article body).
- Google Research Blog RSS currently 503 server-side (external issue).
- `CREATE EXTENSION vector` needs superuser on PG ≤ 16 (compose POSTGRES_USER is
  superuser; managed DBs must pre-create it — documented in DEPLOYMENT.md).

## Test summary (verified)

- Backend: **109 passed on SQLite** (76.9 s) AND **109 passed on real
  Postgres 14 + pgvector 0.8.0** (100.6 s) — Python 3.12.11.
- Frontend: `next build` 17 routes, 0 errors (Next 15.5.29).
- Live ingestion: 447 articles / 437 events from 11/12 healthy real sources.
- Live API smoke: auth, dashboard, research (20/20 citations valid), trends,
  startups, opportunities, 4 briefings, outbox.
- Backup/restore drill: row counts + vector fingerprints identical after restore.