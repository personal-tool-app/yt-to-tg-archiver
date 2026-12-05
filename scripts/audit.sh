#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if [ -x ".venv/Scripts/python.exe" ]; then
  PY=".venv/Scripts/python.exe"
  RUFF=".venv/Scripts/ruff.exe"
  PYTEST=".venv/Scripts/pytest.exe"
elif [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
  RUFF=".venv/bin/ruff"
  PYTEST=".venv/bin/pytest"
else
  PY="python3"
  RUFF="ruff"
  PYTEST="pytest"
fi

echo "[1/7] Checking forbidden code patterns in app/..."
if grep -rnE "libx264|libx265|shell=True|\beval\(|\bexec\(" app/; then
  echo "FAIL: Forbidden codec, shell=True, or eval/exec found" >&2
  exit 1
fi
if grep -rnE "\bprint\(" app/ --exclude="cli.py"; then
  echo "FAIL: print() found outside app/cli.py" >&2
  exit 1
fi
if grep -rnE "\|safe" app/templates/; then
  echo "FAIL: |safe found in templates" >&2
  exit 1
fi

echo "[2/7] Checking SQL locality & no f-string SQL..."
SQL_RE="(SELECT[[:space:]]+.+[[:space:]]+FROM|INSERT[[:space:]]+INTO|UPDATE[[:space:]]+[A-Za-z_]+[[:space:]]+SET|DELETE[[:space:]]+FROM)"
if grep -rnEi "f[\"'][^\"']*$SQL_RE" app/; then
  echo "FAIL: f-string SQL found" >&2
  exit 1
fi
BAD_SQL="$(grep -rnEi "$SQL_RE" app/ --include="*.py" | grep -v "^app/repo.py:" | grep -v "^app/db.py:" || true)"
if [ -n "$BAD_SQL" ]; then
  echo "FAIL: SQL query outside app/repo.py or app/db.py:" >&2
  echo "$BAD_SQL" >&2
  exit 1
fi

echo "[3/7] Checking forbidden dependencies (redis/celery/psycopg)..."
if grep -rnE "^\s*(import|from)\s+(redis|celery|psycopg|psutil|uvloop)\b" app/ requirements*.txt; then
  echo "FAIL: Forbidden dependency imported or listed" >&2
  exit 1
fi

echo "[4/7] Checking --workers 1 in entrypoint and systemd..."
grep -q -- "--workers 1" scripts/entrypoint.sh
grep -q -- "--workers 1" deploy/yt-tg-archiver.service.example

echo "[5/7] Checking Telethon uploader does not .read() media files into RAM..."
if grep -rnE "video_path\.read|open\(" app/worker/uploader.py; then
  echo "FAIL: uploader reads file into RAM instead of passing path" >&2
  exit 1
fi

echo "[6/7] Running ruff check & format --check..."
"$RUFF" check .
"$RUFF" format --check .

echo "[7/7] Running UI rules, UI copy, and route auth verification tests..."
"$PYTEST" -q tests/unit/test_ui_rules.py tests/unit/test_ui_copy.py tests/unit/test_route_auth.py

echo "AUDIT PASSED."
