"""CLI utilities: check-env, verify-telegram, hash-password, backup-db."""

from __future__ import annotations

import argparse
import asyncio
import getpass
import sys
from collections.abc import Sequence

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


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check-env", help="Print sanitized environment and runtime checks")
    sub.add_parser("verify-telegram", help="Verify Telethon bot connection and channel access")
    sub.add_parser("hash-password", help="Generate scrypt hash for ADMIN_PASSWORD_HASH")

    args = parser.parse_args(argv)
    if args.command == "check-env":
        return asyncio.run(_cmd_check_env())
    if args.command == "verify-telegram":
        return asyncio.run(_cmd_verify_telegram())
    if args.command == "hash-password":
        return _cmd_hash_password()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
