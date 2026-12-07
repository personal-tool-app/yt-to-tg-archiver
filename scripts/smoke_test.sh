#!/usr/bin/env bash
set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:8092}"
USERNAME="${ADMIN_USERNAME:-admin}"
PASSWORD="${ADMIN_PASSWORD:?Set ADMIN_PASSWORD before running smoke_test.sh}"

COOKIE_JAR="$(mktemp)"
trap 'rm -f "$COOKIE_JAR"' EXIT

echo "1. Waiting for /healthz at ${BASE_URL}..."
ok=0
for _ in $(seq 1 30); do
  if curl -fsS "${BASE_URL}/healthz" | grep -q '"ok"'; then
    ok=1
    break
  fi
  sleep 1
done
if [ "$ok" -ne 1 ]; then
  echo "FAIL: /healthz did not respond" >&2
  exit 1
fi

echo "2. Logging in..."
curl -fsS -c "$COOKIE_JAR" -b "$COOKIE_JAR" \
  -X POST "${BASE_URL}/login" \
  --data-urlencode "username=${USERNAME}" \
  --data-urlencode "password=${PASSWORD}" \
  -o /dev/null

echo "3. Checking /api/system and /api/worker..."
curl -fsS -b "$COOKIE_JAR" "${BASE_URL}/api/system"
echo ""
curl -fsS -b "$COOKIE_JAR" "${BASE_URL}/api/worker"
echo ""

echo "4. Enqueueing dummy test URL..."
curl -fsS -b "$COOKIE_JAR" \
  -X POST "${BASE_URL}/api/jobs/enqueue" \
  -H "Content-Type: application/json" \
  -d '{"input":"https://www.youtube.com/watch?v=dQw4w9WgXcQ"}'
echo ""

echo "Smoke test PASSED."
