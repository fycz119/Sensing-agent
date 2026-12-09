#!/usr/bin/env bash
# NON-DESTRUCTIVE restore (PART 17): always restores into a NEW database,
# never overwrites the production database automatically.
# Usage: ./scripts/restore.sh backups/sensing_YYYYmmdd_HHMMSS.dump
set -euo pipefail
cd "$(dirname "$0")/.."

DUMP="${1:?Usage: restore.sh <dump-file>}"
[[ -f "$DUMP" ]] || { echo "ERROR: dump file not found: $DUMP" >&2; exit 1; }

if [[ -f "$DUMP.sha256" ]]; then
  echo "==> Verifying checksum"
  sha256sum -c "$DUMP.sha256"
fi
if [[ "$(head -c 5 "$DUMP")" != "PGDMP" ]]; then
  echo "ERROR: not a valid pg_dump custom-format file" >&2
  exit 1
fi

if [[ -f .env ]]; then
  POSTGRES_USER=$(grep -E '^POSTGRES_USER=' .env | cut -d= -f2-)
fi
POSTGRES_USER="${POSTGRES_USER:-sensing}"

STAMP=$(date -u +%Y%m%d_%H%M%S)
TARGET="sensing_restore_${STAMP}"

echo "==> Creating restore database: $TARGET"
docker compose exec -T postgres psql -U "$POSTGRES_USER" -d postgres \
  -c "CREATE DATABASE ${TARGET} OWNER ${POSTGRES_USER};"
docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$TARGET" \
  -c "CREATE EXTENSION IF NOT EXISTS vector;"

echo "==> Restoring dump into $TARGET"
docker compose exec -T postgres pg_restore -U "$POSTGRES_USER" -d "$TARGET" \
  --no-owner --no-privileges --no-comments < "$DUMP"

echo "==> Row counts in restored database"
docker compose exec -T postgres psql -U "$POSTGRES_USER" -d "$TARGET" -c \
  "SELECT 'articles' t, count(*) FROM articles UNION ALL SELECT 'events', count(*) FROM events UNION ALL SELECT 'users', count(*) FROM users;"

cat <<EOF

Restore complete into: $TARGET
Production data was NOT touched. To cut over (manual, deliberate):

  1. docker compose stop backend worker-ingestion worker-research beat
  2. Verify the restored data above looks correct.
  3. Either point SENSING_DATABASE_URL at $TARGET in .env and
     'docker compose up -d', or rename databases during a maintenance
     window:
       ALTER DATABASE sensing RENAME TO sensing_old_<date>;
       ALTER DATABASE $TARGET RENAME TO sensing;
  4. Re-run ./scripts/deploy.sh and check /healthz.

Keep the old database until the cutover is verified, then drop it manually.
EOF