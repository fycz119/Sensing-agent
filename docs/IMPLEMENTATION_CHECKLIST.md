# Implementation Checklist & Follow-up Plan

Last updated: 2026-12-09 (work continues on the cloud VM at
`/home/user/Doubao/chats/38459350902136322/Sensing-agent`).

## Phase status

### Phase 0 — Repository & Infrastructure ✅ (docs/deploy files pending in Phase 7)
- [x] Repository inspection (only LICENSE + MASTER_PROMPT.md existed)
- [x] Project structure (backend / frontend / infrastructure / scripts / docs)
- [x] Architecture document (`docs/ARCHITECTURE.md`)
- [x] FastAPI app factory + structured JSON logging + healthz/readyz
- [x] SQLAlchemy 2.x models — 51 tables, 9 domains + intelligence outputs
- [x] Alembic migrations (upgrade/downgrade tested on SQLite; Postgres path uses same portable types + `CREATE EXTENSION vector`)
- [x] Celery app + Beat schedule + two queues (ingestion / research)
- [x] Environment management (`.env.example`, pydantic-settings, no committed secrets)
- [x] Smoke tests
- [ ] docker-compose.yml / Dockerfiles / Caddyfile (written in Phase 7)

### Phase 1 — Source Registry & Ingestion ✅
- [x] Source / candidate / policy / cursor / run models
- [x] Admin-only approval workflow with valid-transition enforcement + audit log
- [x] RSS, arXiv, GitHub, Hacker News adapters (official APIs/feeds only)
- [x] Incremental cursors (timestamp / ETag / Last-Modified / max-item-id)
- [x] Idempotent ingestion (unique constraints + exact dedup)
- [x] Retries, exponential backoff, rate limits, timeouts
- [x] Per-source failure isolation; ERROR state after 5 consecutive failures
- [x] Integration tests (34 at phase close)
- [x] Live verification (partial): arXiv 50 papers + GitHub 41 repos ingested from real APIs
- [ ] Live verification: Hacker News + RSS feeds (interrupted by host switch — rerun)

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

### Phase 4 — Trend & Startup Intelligence ✅
- [x] Baseline/z-score trend classification; single-source spike discrimination
- [x] Startup funding/launch/acquisition detection (explicit amounts only)
- [x] Opportunity generation (unvalidated, evidence-linked, validation experiments)

### Phase 5 — Briefings & Notifications ✅
- [x] Daily global / AI / startup briefings + weekly trend report (idempotent, data cutoff)
- [x] Event-triggered research via outbox; scheduled research task
- [x] Email channel (opt-in + SMTP), in-app notifications, dedup, delivery history, retries
- [x] Discovery agent: verified candidates → PENDING_REVIEW only

### Phase 6 — Frontend 🔶 IN PROGRESS
- [x] Next.js 15 + TS + Tailwind scaffold; API client + auth; dark/light shell; login page
- [ ] npm install completion (interrupted by host switch — rerun)
- [ ] Pages: Dashboard, Discover, Event Detail, Research Workspace, Topics,
      Sources, Source Approval, Briefings, Weekly Trends, Startup Radar,
      Opportunity Radar, Notifications, Settings, Admin
- [ ] `next build` passes; manual smoke against live backend

### Phase 7 — Production Hardening 🔶 PARTIAL
- [x] AuthN/AuthZ, RBAC, tenant isolation, security tests (109 backend tests passing)
- [x] Secret hygiene test (no keys committed)
- [ ] docker-compose.yml (memory limits per PART 16), backend/frontend Dockerfiles
- [ ] Caddyfile (auto-HTTPS, security headers, compression)
- [ ] scripts/deploy.sh, backup.sh, restore.sh (idempotent; backup/restore test)
- [ ] docs/DEPLOYMENT.md, docs/RUNBOOK.md
- [ ] VPS deployment — BLOCKED: no VPS SSH access / DNS control provided
- [ ] SENSING_BUILD_REPORT.md (final deliverable)

## Immediate next steps (in order)

1. Rerun `npm install` in `frontend/`; finish all 14 pages; `next build` must pass.
2. Rerun live ingestion for Hacker News + RSS to complete acceptance criterion 1.
3. Write Docker Compose + Dockerfiles + Caddyfile + deploy/backup/restore scripts.
4. Run backup/restore test on the dev database; document results honestly.
5. Full backend test suite + frontend build; fix failures.
6. Write `SENSING_BUILD_REPORT.md` with verified facts only.
7. Commit; push to GitHub (see credential note below).

## Outstanding credentials / external requirements

| Requirement | Status | Impact |
|---|---|---|
| GitHub push access from cloud VM | ❌ no SSH key / PAT on VM | Commits are local; push relayed via the Mac's SSH key before shutdown, or provide a PAT |
| LLM API key (OpenAI-compatible or Anthropic) | ❌ not provided | Rule-based fallbacks active; classification/research/briefings work extractively; remote embeddings recommended for production quality |
| SMTP credentials | ❌ not provided | Email delivery skipped honestly; in-app notifications work |
| GitHub token (optional) | ❌ | Anonymous rate limits apply (60 req/h); adapter still functional |
| VPS SSH access + DNS for laizheli.cloud | ❌ | Deployment configs prepared but live deployment NOT performed/verified |
| Product Hunt / YouTube / Reddit / X APIs | ❌ Tier 2/3 | Interfaces documented; not integrated (restricted/licensed) |

## Known limitations

- Local feature-hashing embeddings are weaker than neural embeddings; semantic
  dedup/clustering quality improves materially once an embedding API is set.
- SQLite dev mode computes cosine in Python (fine for tests; production uses pgvector).
- PDF export of reports is via browser print (Markdown export is native).
- Docker/Postgres/Redis are not installed on the dev machines; container-level
  acceptance criteria (12–14) can only be verified on the target VPS.
- HN adapter stores discussion links + titles only (API provides no article body).

## Test summary (verified)

- Backend: **109 passed** (`pytest tests/` — adapters, ingestion, intelligence,
  research, phase 4/5 agents, API/RBAC/tenant isolation, security, workers,
  migrations) on Python 3.12.11 / SQLite.
- Live ingestion: arXiv + GitHub verified against real APIs (91 articles, 86 events).