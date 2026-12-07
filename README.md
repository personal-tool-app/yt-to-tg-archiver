# YT-to-TG Archiver

Web app tự động tải từng video YouTube về VPS bằng `yt-dlp` và tải lên Telegram Channel qua MTProto (`Telethon`, Bot Token), xóa ngay tệp tạm rồi chuyển sang video tiếp theo.

Được tối ưu cho VPS tài nguyên nhỏ (**1 vCPU / ~1GB RAM trống**, container giới hạn `cpus: 0.6`, `mem_limit: 512m`, concurrency = 1, SQLite WAL, không Redis/Celery/Node, không re-encode video).

## Yêu cầu hệ thống

- **Production (Docker):** Docker Engine + Docker Compose v2, tài khoản Bot Telegram làm quản trị viên channel lưu trữ.
- **Dev cục bộ:** Python 3.12 (hỗ trợ 3.11–3.13), `ffmpeg` + `ffprobe`, `deno` (JS runtime cho yt-dlp).

## Cài đặt và chạy nhanh

```bash
cp .env.example .env
chmod 600 .env
# Điền TG_API_ID, TG_API_HASH, TG_BOT_TOKEN, TG_CHANNEL_ID, SESSION_SECRET

docker compose build
# Tạo hash mật khẩu admin và dán vào ADMIN_PASSWORD_HASH trong .env
make hash-password
# Kiểm tra kết nối bot Telegram tới channel
make verify-telegram

docker compose up -d
curl -s http://127.0.0.1:8092/healthz
```

## Chạy dev & kiểm thử (không cần Telegram thật)

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
APP_ENV=test UPLOAD_BACKEND=dummy make dev
make lint
make test
```

## Vận hành thường ngày

- Xem log: `make logs` · Xem trạng thái: `make ps`
- Cập nhật `yt-dlp`: `make update-ytdlp`
- Sao lưu DB (giữ 7 bản mới nhất): `make backup` hoặc `python -m app.cli backup-db`
- Kiểm tra cấu hình môi trường: `python -m app.cli check-env`
- `requirements.lock` là bản snapshot `pip freeze` trên môi trường kiểm thử tham khảo (Windows Python 3.13.6); Docker production cài trực tiếp từ `requirements.txt` trên Python 3.12.
- Chi tiết kiến trúc, API, giao diện, báo cáo kiểm chứng và audit nằm trong thư mục [docs/](docs/) (`VERIFICATION.md`, `FINAL_AUDIT.md`, `HUMAN_TODO.md`, `DECISIONS.md`, `SPEC_ISSUES.md`).
