"""CLI utilities: check-env, verify-telegram, hash-password, backup-db."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import getpass
import os
import sqlite3
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from app.auth import hash_password
from app.config import Settings
from app.errors import AppError
from app.system import check_cryptg, check_ffmpeg, check_js_runtime, get_ytdlp_version
from app.worker.uploader import TelegramUploader


def _mask(value: str) -> str:
    return "***set***" if (value or "").strip() else "(empty)"


async def _cmd_check_env() -> int:
    try:
        settings = Settings()
    except ValidationError as exc:
        print(f"Configuration error:\n{exc}", file=sys.stderr)
        return 1

    js = await check_js_runtime(settings.js_runtime, settings.js_runtime_path)
    print(f"APP_ENV={settings.app_env}")
    print(f"UPLOAD_BACKEND={settings.upload_backend}")
    print(f"DATA_DIR={settings.data_dir}")
    print(f"TMP_DIR={settings.tmp_dir}")
    print(f"DB_PATH={settings.db_file}")
    print(f"TG_API_ID={'***set***' if settings.tg_api_id else '(empty)'}")
    print(f"TG_API_HASH={_mask(settings.tg_api_hash)}")
    print(f"TG_BOT_TOKEN={_mask(settings.tg_bot_token)}")
    print(f"TG_CHANNEL_ID={settings.tg_channel_id}")
    print(f"SESSION_SECRET={_mask(settings.session_secret)}")
    print(f"ADMIN_PASSWORD_HASH={_mask(settings.admin_password_hash)}")
    print(f"yt-dlp={get_ytdlp_version()}")
    print(f"ffmpeg_available={check_ffmpeg()}")
    print(f"js_runtime={js}")
    print(f"cryptg={check_cryptg()}")
    return 0


async def _cmd_verify_telegram() -> int:
    try:
        settings = Settings()
    except ValidationError as exc:
        print(f"Configuration error:\n{exc}", file=sys.stderr)
        return 1

    uploader = TelegramUploader(settings)
    try:
        await uploader.connect()
        info = await uploader.verify_target()
        print(f"Bot: @{info['bot_username']}")
        print(f"Channel: {info['channel_title']} ({info['channel_id']})")
        print(f"post messages = {'OK' if info['can_post'] else 'MISSING'}")

        assert uploader._client is not None and uploader._target is not None
        msg = await uploader._client.send_message(uploader._target, "archiver check")
        if info["can_delete"]:
            await uploader._client.delete_messages(uploader._target, [msg.id])
            print("Test message sent and deleted OK.")
        else:
            print(f"Test message sent (message_id={msg.id}; delete permission not granted).")
        return 0
    except AppError as exc:
        print(f"Telegram verification failed [{exc.code}]: {exc.message}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Telegram verification failed: {exc}", file=sys.stderr)
        return 1
    finally:
        await uploader.disconnect()


def _cmd_hash_password() -> int:
    pw = getpass.getpass("Admin password: ")
    if not pw:
        print("Password cannot be empty.", file=sys.stderr)
        return 1
    pw2 = getpass.getpass("Confirm password: ")
    if pw != pw2:
        print("Passwords do not match.", file=sys.stderr)
        return 1
    print(hash_password(pw))
    return 0


def backup_database(db_path: Path, backup_dir: Path | None = None, *, keep: int = 7) -> Path:
    """Create an online SQLite backup via sqlite3.Connection.backup and retain newest `keep`."""
    if not db_path.is_file():
        raise FileNotFoundError(f"Database file not found: {db_path}")

    target_dir = backup_dir or (db_path.parent / "backups")
    target_dir.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(target_dir, 0o700)

    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dest = target_dir / f"archiver-{ts}.db"
    if dest.exists():
        ts_micro = datetime.now(UTC).strftime("%Y%m%dT%H%M%S_%fZ")
        dest = target_dir / f"archiver-{ts_micro}.db"

    src_conn = sqlite3.connect(str(db_path))
    dst_conn = sqlite3.connect(str(dest))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    with contextlib.suppress(OSError):
        os.chmod(dest, 0o600)

    backups = sorted(target_dir.glob("archiver-*.db"), key=lambda p: p.name, reverse=True)
    for old in backups[keep:]:
        old.unlink(missing_ok=True)
    return dest


def _cmd_backup_db() -> int:
    try:
        settings = Settings()
    except ValidationError as exc:
        print(f"Configuration error:\n{exc}", file=sys.stderr)
        return 1
    try:
        dest = backup_database(settings.db_file)
        print(f"Backup created: {dest}")
        return 0
    except Exception as exc:
        print(f"Backup failed: {exc}", file=sys.stderr)
        return 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check-env", help="Print sanitized environment and runtime checks")
    sub.add_parser("verify-telegram", help="Verify Telethon bot connection and channel access")
    sub.add_parser("hash-password", help="Generate scrypt hash for ADMIN_PASSWORD_HASH")
    sub.add_parser("backup-db", help="Backup SQLite database and keep 7 newest snapshots")

    args = parser.parse_args(argv)
    if args.command == "check-env":
        return asyncio.run(_cmd_check_env())
    if args.command == "verify-telegram":
        return asyncio.run(_cmd_verify_telegram())
    if args.command == "hash-password":
        return _cmd_hash_password()
    if args.command == "backup-db":
        return _cmd_backup_db()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
