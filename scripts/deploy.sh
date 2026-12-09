#!/usr/bin/env bash
# Idempotent deployment (PART 17). Never destroys volumes or data.
# Usage: ./scripts/deploy.sh
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ ! -f .env ]]; then
  echo "ERROR: .env not found. Copy .env.example to .env and fill in secrets first." >&2
  exit 1
fi
if grep -q "CHANGE_ME" .env; then
  echo "ERROR: .env still contains CHANGE_ME placeholders. Set real secrets first." >&2
  exit 1
fi

COMPOSE="docker compose"
command -v docker >/dev/null || { echo "ERROR: docker not installed" >&2; exit 1; }

echo "==> Building images"
$COMPOSE build

echo "==> Starting datastore services"
$COMPOSE up -d postgres redis

echo "==> Waiting for postgres to become healthy"
for i in $(seq 1 60); do
  status=$($COMPOSE ps postgres --format '{{.Health}}' 2>/dev/null || true)
  [[ "$status" == "healthy" ]] && break
  sleep 2
done
if [[ "${status:-}" != "healthy" ]]; then
  echo "ERROR: postgres did not become healthy in time" >&2
  exit 1
fi

echo "==> Applying database migrations (alembic upgrade head)"
$COMPOSE run --rm --no-deps backend alembic upgrade head

echo "==> Starting application services"
$COMPOSE up -d --remove-orphans

echo "==> Service status"
$COMPOSE ps

echo "==> API health check (internal, retries while uvicorn starts)"
ok=""
for i in $(seq 1 30); do
  if $COMPOSE exec -T backend python -c \
    "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=5).read().decode())"; then
    ok=1; break
  fi
  sleep 2
done
if [[ -z "$ok" ]]; then
  echo "ERROR: API did not become healthy in time" >&2
  exit 1
fi

echo "Deploy complete. Public entry: https://sensing.laizheli.cloud"