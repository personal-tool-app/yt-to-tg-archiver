#!/usr/bin/env bash
set -euo pipefail

CONTAINER="${1:-yt-tg-archiver}"
DURATION_SEC="${DURATION_SEC:-600}"
INTERVAL_SEC="${INTERVAL_SEC:-5}"
OUT_FILE="${OUT_FILE:-measure_stats.log}"

echo "Sampling docker stats for ${CONTAINER} every ${INTERVAL_SEC}s for ${DURATION_SEC}s..."
: > "$OUT_FILE"
END=$((SECONDS + DURATION_SEC))
while [ "$SECONDS" -lt "$END" ]; do
  TS="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  LINE="$(docker stats --no-stream --format '{{.CPUPerc}} {{.MemUsage}} {{.MemPerc}}' "$CONTAINER" 2>/dev/null || echo "N/A")"
  echo "${TS} ${LINE}" | tee -a "$OUT_FILE"
  sleep "$INTERVAL_SEC"
done

echo "OOMKilled=$(docker inspect -f '{{.State.OOMKilled}}' "$CONTAINER" 2>/dev/null || echo unknown)"
