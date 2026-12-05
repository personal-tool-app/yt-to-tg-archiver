"""SQLite connection, PRAGMA configuration, UTC time helper, and v1 migration."""

from __future__ import annotations

import asyncio
import contextlib
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from weakref import WeakKeyDictionary

import aiosqlite

SCHEMA_V1_SQL = """
CREATE TABLE IF NOT EXISTS sources (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  kind           TEXT    NOT NULL CHECK (kind IN ('video_list','channel','playlist')),
  input_url      TEXT    NOT NULL,
  title          TEXT,
  status         TEXT    NOT NULL DEFAULT 'resolving'
                 CHECK (status IN ('resolving','ready','failed')),
  total_found    INTEGER NOT NULL DEFAULT 0,
  added          INTEGER NOT NULL DEFAULT 0,
  duplicates     INTEGER NOT NULL DEFAULT 0,
  invalid        INTEGER NOT NULL DEFAULT 0,
  error_message  TEXT,
  created_at     TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  finished_at    TEXT
);

CREATE TABLE IF NOT EXISTS jobs (
  id                    INTEGER PRIMARY KEY AUTOINCREMENT,
  youtube_video_id      TEXT    NOT NULL UNIQUE
                        CHECK (length(youtube_video_id) = 11),
  url                   TEXT    NOT NULL,
  source_id             INTEGER REFERENCES sources(id) ON DELETE SET NULL,

  title                 TEXT,
  channel_title         TEXT,
  upload_date           TEXT,
  duration_sec          INTEGER,
  width                 INTEGER,
  height                INTEGER,

  status                TEXT    NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending','downloading','uploading','done','failed')),
  priority              INTEGER NOT NULL DEFAULT 0,
  attempts              INTEGER NOT NULL DEFAULT 0,
  max_attempts          INTEGER NOT NULL DEFAULT 3,
  next_attempt_at       TEXT,
  phase_detail          TEXT
                        CHECK (phase_detail IS NULL OR phase_detail IN
                          ('extracting','merging','probing','thumbnail','flood_wait')),
  wait_until            TEXT,

  progress_percent      REAL    NOT NULL DEFAULT 0
                        CHECK (progress_percent >= 0 AND progress_percent <= 100),
  speed_bps             INTEGER,
  eta_sec               INTEGER,

  selected_format       TEXT,
  selected_height       INTEGER,
  estimated_size_bytes  INTEGER,
  file_size_bytes       INTEGER,
  is_streamable         INTEGER NOT NULL DEFAULT 1 CHECK (is_streamable IN (0,1)),

  error_code            TEXT,
  error_message         TEXT,

  telegram_chat_id      INTEGER,
  telegram_message_id   INTEGER,
  telegram_link         TEXT,

  created_at            TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at            TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  started_at            TEXT,
  finished_at           TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_status_id   ON jobs(status, id);
CREATE INDEX IF NOT EXISTS idx_jobs_pending_q
  ON jobs(priority DESC, id ASC) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS idx_jobs_source      ON jobs(source_id);
CREATE INDEX IF NOT EXISTS idx_jobs_done_time   ON jobs(finished_at DESC) WHERE status = 'done';
CREATE INDEX IF NOT EXISTS idx_jobs_updated     ON jobs(updated_at DESC);

CREATE TRIGGER IF NOT EXISTS trg_jobs_touch
AFTER UPDATE ON jobs
FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
BEGIN
  UPDATE jobs SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = NEW.id;
END;

CREATE TABLE IF NOT EXISTS job_logs (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id      INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  level       TEXT    NOT NULL CHECK (level IN ('info','warn','error')),
  message     TEXT    NOT NULL,
  created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_job_logs_job  ON job_logs(job_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_job_logs_time ON job_logs(created_at);

CREATE TABLE IF NOT EXISTS app_state (
  key         TEXT PRIMARY KEY,
  value       TEXT NOT NULL,
  updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
INSERT OR IGNORE INTO app_state(key, value) VALUES ('worker_paused','0'), ('pause_reason','');

PRAGMA user_version = 1;
"""

PRAGMAS = (
    "PRAGMA journal_mode = WAL;",
    "PRAGMA synchronous = NORMAL;",
    "PRAGMA foreign_keys = ON;",
    "PRAGMA busy_timeout = 5000;",
    "PRAGMA cache_size = -2000;",
    "PRAGMA temp_store = MEMORY;",
    "PRAGMA mmap_size = 0;",
)


def utcnow_iso() -> str:
    """Return current UTC timestamp formatted as YYYY-MM-DDTHH:MM:SS.mmmZ."""
    now = datetime.now(UTC)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


async def connect(db_path: Path) -> aiosqlite.Connection:
    """Open an aiosqlite connection with WAL and resource-bounded PRAGMAs."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = await aiosqlite.connect(db_path, isolation_level=None)
    with contextlib.suppress(OSError):
        os.chmod(db_path, 0o600)
    conn.row_factory = aiosqlite.Row
    for stmt in PRAGMAS:
        await conn.execute(stmt)
    return conn


_TX_LOCKS: WeakKeyDictionary[aiosqlite.Connection, asyncio.Lock] = WeakKeyDictionary()
_ACTIVE_TX_CONNS: ContextVar[frozenset[int]] = ContextVar("_ACTIVE_TX_CONNS", default=frozenset())


@asynccontextmanager
async def transaction(conn: aiosqlite.Connection) -> AsyncIterator[None]:
    """Run operations inside an explicit IMMEDIATE transaction (reentrant and task-safe)."""
    cid = id(conn)
    active = _ACTIVE_TX_CONNS.get()
    if cid in active:
        yield
        return

    lock = _TX_LOCKS.get(conn)
    if lock is None:
        lock = asyncio.Lock()
        _TX_LOCKS[conn] = lock

    async with lock:
        token = _ACTIVE_TX_CONNS.set(active | {cid})
        await conn.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            if conn.in_transaction:
                await asyncio.shield(conn.execute("ROLLBACK"))
            raise
        else:
            if conn.in_transaction:
                await asyncio.shield(conn.execute("COMMIT"))
        finally:
            _ACTIVE_TX_CONNS.reset(token)


async def init_db(conn: aiosqlite.Connection) -> int:
    """Apply pending schema migrations idempotently and return current user_version."""
    async with conn.execute("PRAGMA user_version") as cur:
        row = await cur.fetchone()
    version = int(row[0]) if row is not None else 0
    if version < 1:
        await conn.executescript(SCHEMA_V1_SQL)
        async with conn.execute("PRAGMA user_version") as cur:
            row = await cur.fetchone()
        version = int(row[0]) if row is not None else 0
    return version


async def quick_check(conn: aiosqlite.Connection) -> tuple[bool, str]:
    """Run SQLite PRAGMA quick_check and return (is_ok, detail)."""
    async with conn.execute("PRAGMA quick_check") as cur:
        rows = await cur.fetchall()
    results = [str(r[0]) for r in rows]
    ok = len(results) == 1 and results[0].lower() == "ok"
    return ok, "; ".join(results)


async def checkpoint_wal(conn: aiosqlite.Connection) -> None:
    """Truncate WAL file on clean shutdown."""
    await conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
