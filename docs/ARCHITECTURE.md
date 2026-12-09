# Sensing Global Intelligence — Architecture

## Overview

Modular monolith. One FastAPI backend, two Celery worker queues (ingestion /
research), Celery Beat scheduler, PostgreSQL 16 + pgvector, Redis (broker only —
never the sole durable state), Next.js frontend, Caddy reverse proxy. All
services run under Docker Compose on a 2 vCPU / 8 GB Ubuntu VPS.

```
                ┌────────────┐      ┌──────────────────────────────┐
  Browser ────► │   Caddy    │ ───► │ frontend (Next.js, :3000)    │
                │ auto-HTTPS │      └──────────────────────────────┘
                │            │      ┌──────────────────────────────┐
                │            │ ───► │ backend (FastAPI, :8000)     │
                └────────────┘      │  REST API + auth + RBAC      │
                                    └───────┬──────────────────────┘
                                            │ SQLAlchemy 2.x
                                    ┌───────▼──────────┐   ┌─────────┐
                                    │ PostgreSQL 16    │   │ Redis   │
                                    │ + pgvector       │   │ broker  │
                                    └───────▲──────────┘   └────┬────┘
                                            │                   │
                     ┌──────────────────────┴───────┐   ┌───────▼────────┐
                     │ worker-ingestion (concurrency 1) │ beat (schedule)│
                     │ worker-research  (concurrency 1) └────────────────┘
                     └──────────────────────────────┘
```

## Backend modules (`backend/app/`)

| Module | Responsibility |
|---|---|
| `config.py` | Pydantic settings, all secrets from env (`SENSING_*`) |
| `db.py` | Engine/session; dialect-portable UUID/JSONB/Vector types (Postgres prod, SQLite dev/test) |
| `core/security.py` | PBKDF2-SHA256 passwords, JWT sessions, RBAC dependencies |
| `core/url_safety.py` | SSRF guard: scheme allowlist, private/loopback/link-local IP blocking, DNS re-resolution |
| `core/logging.py` | Structured JSON logs |
| `models/` | 51 tables across 9 domains (source/content/event/user/research/agent/scheduling/llm/notification) + trend/startup/opportunity outputs |
| `llm/provider.py` | Provider-independent interface: OpenAI-compatible (incl. self-hosted vLLM/llama.cpp), Anthropic; timeouts, bounded retries, cost estimation |
| `llm/budget.py` | Usage/cost records, daily + per-task budget enforcement |
| `llm/embeddings.py` | Remote embeddings or deterministic feature-hashing fallback (provider recorded on every vector) |
| `sources/` | SourceAdapter contract (discover/fetch/normalize/validate/health_check/cursors); RSS, arXiv, GitHub, Hacker News adapters; conditional GET, rate limits, backoff |
| `agents/ingestion.py` | FETCH→PARSE→NORMALIZE→VALIDATE→EXACT DEDUP→CLASSIFY→ENTITIES→EMBED→EVENT MATCH→PERSIST; idempotent, per-source failure isolation, persistent cursors |
| `agents/intelligence.py` | Hierarchical taxonomy; rule classifier + optional budget-checked LLM classification |
| `agents/entities.py` | Gazetteer + pattern extraction, alias resolution to canonical entities |
| `agents/dedup.py` | Exact (URL/external-id/hash) + semantic (cosine/title/entity/time) dedup with stored decisions |
| `agents/clustering.py` | Multi-signal event matching (never embedding-only), confidence + rationale, manual merge/split |
| `agents/scoring.py` | Explainable importance: stored components + weights + reasons |
| `agents/research.py` | Resumable 11-step state machine; evidence typing (original/source-reported/independent/contradictory/analysis/hypothesis); claim-evidence links; reference validation against stored articles |
| `agents/trends.py` | 28-day baselines, z-scores; emerging/growing/established/declining/spike; single-source virality capped at "spike" |
| `agents/startups.py` | Funding/launch/acquisition extraction; amounts only when explicitly announced |
| `agents/opportunities.py` | Evidence-backed unvalidated opportunities with risks + validation experiments |
| `agents/briefing.py` | Daily global/AI/startup + weekly trend briefings; balanced categories; data cutoff; idempotent per period |
| `agents/notifications.py` | Preference-gated email (explicit opt-in + SMTP), dedup keys, delivery history, bounded retries |
| `agents/discovery.py` | Verified candidate proposals → PENDING_REVIEW; never auto-activates |
| `agents/source_admin.py` | State machine DISCOVERED→PENDING_REVIEW→APPROVED→ACTIVE (+REJECTED/PAUSED/DISABLED/ERROR); admin-only transitions; audit log |
| `workers/` | Celery app, Beat schedule (PART 9 intervals), durable TaskRun state, idempotency keys, dead letters + replay, transactional outbox |
| `api/` | auth, sources (+approval), articles/events (+merge/split), research (+md export), topics, trends/startups/opportunities, briefings, notifications (+prefs/saved), admin (usage/costs/budgets/audit/trigger), dashboard, healthz/readyz |

## Autonomy & safety boundaries

- Agents use predefined tools only; no shell/arbitrary network access.
- Discovered sources can never activate themselves — admin approval required.
- Retrieved content is untrusted data; prompt-injection text is stored inertly.
- Research external fetches pass the SSRF guard (public http(s) only).
- LLM calls are budget-checked (daily + per-task) and usage/cost-recorded.
- Tenant isolation on research jobs, saved items, notifications, topics.

## Data durability

- All task/job/cursor state lives in the database; Redis is transport only.
- Idempotency via unique constraints (articles, task idempotency keys, briefing
  periods, notification dedup keys, outbox dedup keys).
- Transactional outbox for briefing→notification and event→research dispatch.
- Dead-letter store with admin replay.

## Dialect strategy

Production: PostgreSQL 16 + pgvector (`Vector(256)`, JSONB, native UUID).
Dev/test: SQLite (JSON-encoded vectors, Python-side cosine). The same Alembic
migration renders per-dialect via the portable types in `app/db.py`.

## Frontend

Next.js 15 (App Router) + TypeScript + Tailwind; client-side fetch against the
REST API with JWT; dark/light themes; 14 pages (see IMPLEMENTATION_CHECKLIST).

## Deployment

`docker-compose.yml` with memory caps per PART 16; Caddy terminates TLS for
`sensing.laizheli.cloud` / `api.sensing.laizheli.cloud`; only 80/443 exposed.
See `docs/DEPLOYMENT.md` and `docs/RUNBOOK.md` (pending — Phase 7).