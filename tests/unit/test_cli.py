"""Unit tests for CLI backup-db retention and check-env."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from app.cli import backup_database, main


def test_backup_database_retains_7_newest(tmp_path: Path) -> None:
    db_file = tmp_path / "data" / "archiver.db"
    db_file.parent.mkdir(parents=True)
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE t (x INT)")
    conn.execute("INSERT INTO t VALUES (42)")
    conn.commit()
    conn.close()

    backup_dir = db_file.parent / "backups"
    backup_dir.mkdir()
    for i in range(9):
        (backup_dir / f"archiver-2026010{i}T000000Z.db").write_bytes(b"old")

    dest = backup_database(db_file, backup_dir=backup_dir, keep=7)
    assert dest.is_file()
    remaining = sorted(backup_dir.glob("archiver-*.db"))
    assert len(remaining) == 7
    assert dest in remaining

    check = sqlite3.connect(str(dest))
    row = check.execute("SELECT x FROM t").fetchone()
    check.close()
    assert row == (42,)


def test_cli_check_env_runs_cleanly(capsys: object) -> None:
    rc = main(["check-env"])
    assert rc == 0
