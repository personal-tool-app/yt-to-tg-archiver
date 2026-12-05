"""Unit tests for SQLite connection, PRAGMAs, and idempotent v1 migration."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

from app.db import checkpoint_wal, connect, init_db, quick_check, transaction, utcnow_iso


def test_utcnow_iso_format() -> None:
    ts = utcnow_iso()
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z", ts)


async def test_init_db_idempotent_and_schema_objects(tmp_path: Path) -> None:
    db_file = tmp_path / "test.db"
    conn = await connect(db_file)
    try:
        v1 = await init_db(conn)
        v2 = await init_db(conn)
        assert v1 == 1
        assert v2 == 1

        async with conn.execute("PRAGMA journal_mode") as cur:
            jm = (await cur.fetchone())[0]
        assert str(jm).lower() == "wal"

        async with conn.execute("PRAGMA foreign_keys") as cur:
            fk = (await cur.fetchone())[0]
        assert fk == 1

        async with conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ) as cur:
            tables = {r[0] for r in await cur.fetchall()}
        assert tables == {"sources", "jobs", "job_logs", "app_state"}

        async with conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name NOT LIKE 'sqlite_%'"
        ) as cur:
            indexes = {r[0] for r in await cur.fetchall()}
        assert indexes == {
            "idx_jobs_status_id",
            "idx_jobs_pending_q",
            "idx_jobs_source",
            "idx_jobs_done_time",
            "idx_jobs_updated",
            "idx_job_logs_job",
            "idx_job_logs_time",
        }

        async with conn.execute("SELECT name FROM sqlite_master WHERE type='trigger'") as cur:
            triggers = {r[0] for r in await cur.fetchall()}
        assert triggers == {"trg_jobs_touch"}

        async with conn.execute("SELECT key, value FROM app_state") as cur:
            state = {r["key"]: r["value"] for r in await cur.fetchall()}
        assert state["worker_paused"] == "0"
        assert state["pause_reason"] == ""

        ok, msg = await quick_check(conn)
        assert ok is True
        assert msg.lower() == "ok"

        await checkpoint_wal(conn)
    finally:
        await conn.close()


async def test_transaction_rollback_and_reentrant(tmp_path: Path) -> None:
    db_file = tmp_path / "tx.db"
    conn = await connect(db_file)
    try:
        await init_db(conn)
        try:
            async with transaction(conn):
                await conn.execute("INSERT INTO app_state(key, value) VALUES ('k1', 'v1')")
                raise RuntimeError("boom")
        except RuntimeError:
            pass

        async with conn.execute("SELECT value FROM app_state WHERE key='k1'") as cur:
            assert await cur.fetchone() is None

        async with transaction(conn), transaction(conn):
            await conn.execute("INSERT INTO app_state(key, value) VALUES ('k2', 'v2')")

        async with conn.execute("SELECT value FROM app_state WHERE key='k2'") as cur:
            row = await cur.fetchone()
            assert row is not None and row["value"] == "v2"

        # Two concurrent tasks sharing one connection must serialize cleanly
        async def write_key(idx: int) -> None:
            async with transaction(conn):
                await asyncio.sleep(0.01)
                await conn.execute(
                    "INSERT INTO app_state(key, value) VALUES (?, ?)",
                    (f"conc_{idx}", str(idx)),
                )

        await asyncio.gather(write_key(1), write_key(2), write_key(3))
        async with conn.execute("SELECT COUNT(*) FROM app_state WHERE key LIKE 'conc_%'") as cur:
            cnt_row = await cur.fetchone()
            assert cnt_row is not None and int(cnt_row[0]) == 3
    finally:
        await conn.close()
