#!/bin/sh
set -eu
mkdir -p "${DATA_DIR:-/app/data}" "${TMP_DIR:-/app/tmp}"
PRIO="nice -n 19"
if ionice -c 3 true 2>/dev/null; then PRIO="nice -n 19 ionice -c 3"; fi
# shellcheck disable=SC2086
exec $PRIO uvicorn app.main:app --host "${APP_HOST:-0.0.0.0}" --port "${APP_PORT:-8080}" \
     --workers 1 --no-access-log --timeout-graceful-shutdown 30
