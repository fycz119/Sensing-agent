#!/usr/bin/env bash
# Read-only check that the public API allowlist is working through the edge.
#
# Usage: ./scripts/check-public-api.sh
# Env:
#   PUBLIC_BASE     base URL (default https://api.sensing.laizheli.cloud)
#   CURL_TIMEOUT    per-request timeout in seconds (default 15)
#   DRY_RUN         set to 1 to print URLs without requesting them
set -euo pipefail

PUBLIC_BASE="${PUBLIC_BASE:-https://api.sensing.laizheli.cloud}"
CURL_TIMEOUT="${CURL_TIMEOUT:-15}"
ENDPOINTS=(overview briefings events trends startups opportunities research)

failed=0
for endpoint in "${ENDPOINTS[@]}"; do
  url="${PUBLIC_BASE%/}/api/public/${endpoint}"
  if [[ "${DRY_RUN:-0}" == "1" ]]; then
    printf 'DRY_RUN %s\n' "$url"
    continue
  fi
  code=$(curl -sS -o /dev/null -w '%{http_code}' --max-time "$CURL_TIMEOUT" "$url" 2>/dev/null || true)
  if [[ "$code" == "200" ]]; then
    printf 'OK   %s %s\n' "$code" "$url"
  else
    printf 'FAIL %s %s\n' "${code:-error}" "$url" >&2
    failed=$((failed + 1))
  fi
done

if (( failed > 0 )); then
  printf 'Public API check failed: %d endpoint(s)\n' "$failed" >&2
  exit 1
fi
printf 'Public API check OK (%d endpoints)\n' "${#ENDPOINTS[@]}"
