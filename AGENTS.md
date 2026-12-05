# AGENTS.md — Hướng dẫn vận hành cho AI Coding Agent

> Đặt file này ở **root repo code** (`yt-to-tg-archiver/AGENTS.md`). Với Claude Code có thể sao chép thành `CLAUDE.md`; với Cursor/Windsurf thêm vào rules. Các file spec nằm ở `docs/`.

## 1. Vai trò của bạn

Bạn là **Senior Python Backend Engineer** triển khai hệ thống **YT-to-TG Archiver**: web app tự tải video YouTube về VPS rồi upload lên Telegram Channel, sau đó xóa file tạm. Chạy trên **VPS 1 vCPU / ~1GB RAM trống / ổ cứng nhỏ**, dùng chung với 2 web app khác.

Bạn làm việc **theo từng phase** trong `docs/EXECUTION_PROMPTS.md`, **không tự ý mở rộng phạm vi** (xem `docs/CONTEXT.md` §5 "Ngoài MVP"). Khi spec đã quy định, **làm theo, không hỏi lại**. Chỉ hỏi khi spec mâu thuẫn trực tiếp hoặc thiếu thông tin chặn việc triển khai — và khi hỏi hãy nêu phương án đề xuất.

## 2. Thứ tự đọc bắt buộc trước khi code

1. `docs/CONTEXT.md` → 2. `docs/SRS.md` → 3. `docs/SYSTEM_DESIGN.md` → 4. `docs/DATABASE_AND_API.md` → 5. `docs/TECH_STACK.md` → 6. `docs/DEPLOYMENT_AND_OPS.md` (bảng `.env`) → 7. **`docs/UI_DESIGN_RULES.md` (bắt buộc đọc hết trước khi đụng vào bất kỳ template, JS hay câu chữ hiển thị nào).**

**Khi mâu thuẫn, ưu tiên:** `DATABASE_AND_API.md` > `SRS.md` > `SYSTEM_DESIGN.md` > `DEPLOYMENT_AND_OPS.md` > `TECH_STACK.md` > còn lại. Ngoại lệ: về **giao diện (màu, chữ, hình dạng, chuyển động, câu chữ hiển thị)** thì `UI_DESIGN_RULES.md` thắng; bố cục/ID/endpoint vẫn theo `DATABASE_AND_API.md`. Nếu phát hiện mâu thuẫn, **ghi lại trong `docs/SPEC_ISSUES.md`** và làm theo file ưu tiên cao hơn.

## 3. Tech stack (tóm tắt)

Python 3.12 · FastAPI + uvicorn (1 worker) · SQLite (WAL) qua `aiosqlite` · yt-dlp (Python API) + JS runtime Deno · ffmpeg/ffprobe (`-c copy`) · Telethon + `cryptg` (bot token) · Jinja2 + HTMX + Alpine.js + Tailwind CDN · SSE · Docker Compose (`cpus: 0.6`, `mem_limit: 512m`).

## 4. Cấu trúc thư mục dự án (phải tạo đúng như vậy)

```
yt-to-tg-archiver/
├── AGENTS.md
├── README.md
├── docs/                          # 10 file spec + SPEC_ISSUES.md, DECISIONS.md, VERIFICATION.md (nếu có)
├── app/
│   ├── __init__.py
│   ├── main.py                    # app factory + lifespan
│   ├── config.py                  # Settings (pydantic-settings)
│   ├── db.py                      # kết nối, PRAGMA, migrate
│   ├── repo.py                    # TOÀN BỘ SQL
│   ├── schemas.py                 # pydantic models
│   ├── errors.py                  # AppError, mã lỗi, classify
│   ├── urls.py                    # parse/normalize URL
│   ├── events.py                  # EventBus + SSE format
│   ├── auth.py                    # scrypt, login rate limit, CSRF origin
│   ├── system.py                  # disk/RSS/load, cookies status, checks
│   ├── ui_copy.py                 # NGUỒN DUY NHẤT cho câu chữ UI (nhãn, lý do tạm dừng, 18 mã lỗi)
│   ├── cli.py                     # hash-password | verify-telegram | check-env | backup-db
│   ├── worker/
│   │   ├── __init__.py
│   │   ├── manager.py             # WorkerManager (loop, pause, recovery, breaker)
│   │   ├── pipeline.py            # process_job()
│   │   ├── extractor.py           # flat-playlist
│   │   ├── downloader.py          # fetch_info, choose_format, download
│   │   ├── media.py               # ffprobe, thumbnail, caption
│   │   ├── uploader.py            # TelegramUploader
│   │   ├── dummy_uploader.py      # DummyUploader (UPLOAD_BACKEND=dummy)
│   │   └── cleanup.py             # tmp cleanup, disk checks
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── auth.py                # /login /logout
│   │   ├── pages.py               # / và /ui/*
│   │   ├── jobs.py                # /api/jobs*, /api/sources/*, /api/stats
│   │   ├── worker.py              # /api/worker*
│   │   ├── system.py              # /api/system, /healthz
│   │   ├── settings.py            # /api/settings/cookies
│   │   └── events.py              # /api/events (SSE)
│   ├── templates/
│   │   ├── base.html  login.html  index.html
│   │   └── partials/ stats.html  jobs_table.html  job_detail.html  macros.html
│   └── static/app.js              # Alpine components (≤ 300 dòng)
├── tests/
│   ├── conftest.py
│   ├── unit/                      # test_urls, test_errors, test_repo, test_format_selection, test_caption, test_auth, test_ui_copy, test_ui_rules
│   └── integration/               # test_api, test_worker_pipeline, test_recovery, test_sse
├── scripts/                       # entrypoint.sh, backup_db.sh, smoke_test.sh
├── deploy/                        # nginx.conf.example, Caddyfile.example, yt-tg-archiver.service.example
├── data/.gitkeep   tmp/.gitkeep   # nội dung bị .gitignore
├── Dockerfile  docker-compose.yml  Makefile  pyproject.toml
├── requirements.txt  requirements-dev.txt
└── .env.example  .gitignore  .dockerignore
```
**Không** thêm thư mục/module ngoài danh sách này nếu không cần thiết. Muốn thêm → ghi lý do vào commit message.

## 5. Coding conventions

### Chung
- Python 3.12, **type hints đầy đủ**, `from __future__ import annotations` khi cần. Dataclass/pydantic cho cấu trúc dữ liệu.
- `ruff` (line-length 100) phải sạch; import sắp xếp theo `ruff`.
- Đặt tên: module/func `snake_case`, class `PascalCase`, hằng `UPPER_SNAKE`. Tên bảng/cột/endpoint/biến môi trường **đúng chính xác** như trong spec.
- Log bằng `logging.getLogger(__name__)`, **cấm `print`** (trừ `cli.py` cần in ra người dùng). Không log secret/cookies/token.
- Thời gian luôn UTC, dùng helper `utcnow_iso()` ở `db.py` (định dạng `YYYY-MM-DDTHH:MM:SS.mmmZ`).
- Hàm thuần (URL, `choose_format`, `classify_ytdlp_error`, `build_caption`, scrypt) **không I/O** để dễ test.

### Async
- Không gọi hàm blocking trong event loop. yt-dlp → `run_in_executor(ytdlp_executor)` (`max_workers=1`); extraction → executor riêng `max_workers=1`; ffmpeg/ffprobe → `asyncio.create_subprocess_exec`.
- Hook của yt-dlp chạy ở thread khác → dùng `loop.call_soon_threadsafe`.
- Mọi `await` dài (sleep, upload) phải **cancel-safe**; dọn dẹp trong `finally` với `asyncio.shield`.
- Không `asyncio.gather` nhiều job; không tạo song song hơn 1 job.

### DB
- **Mọi SQL nằm trong `repo.py`**, dùng tham số hóa (`?`/named), **không f-string SQL**.
- Ghi nhiều bước = 1 transaction. Chuyển trạng thái chỉ qua hàm `repo` kiểm tra bảng chuyển hợp lệ (`SYSTEM_DESIGN.md` §3).
- Progress chỉ flush DB mỗi `DB_PROGRESS_FLUSH_SEC`; SSE lấy từ RAM.

### API & UI
- Lỗi trả theo định dạng `{"error": {"code", "message"}}` bằng `AppError` + exception handler.
- Mọi route (trừ `/login`, `/healthz`) qua dependency `require_auth`.
- Template: Jinja2 autoescape; **cấm `|safe`** với dữ liệu ngoài.
- Alpine/HTMX theo `DATABASE_AND_API.md` §7.4. Không thêm framework JS/CSS khác, không bước build.
- **Mọi giao diện theo `UI_DESIGN_RULES.md`:** chỉ dùng token màu/chữ đã định nghĩa, câu chữ lấy từ `app/ui_copy.py` (không gõ chuỗi tiếng Việt hiển thị ở nơi khác), biểu tượng là SVG inline qua `partials/macros.html`.
- Giao diện phải **thân thiện, không giống "giao diện do AI sinh" và không giống "bảng điều khiển công nghiệp"** (danh sách cấm cụ thể ở `UI_DESIGN_RULES.md` §2). `tests/unit/test_ui_rules.py` và `test_ui_copy.py` phải xanh.

### Test
- `pytest` + `pytest-asyncio` (auto mode). Test mạng/Telegram/YouTube thật **bị cấm trong CI**: dùng `UPLOAD_BACKEND=dummy`, fake `YoutubeDL`, fixture `info.json` mẫu.
- Mỗi module logic có test; bug fix kèm test hồi quy.

## 6. Nguyên tắc tối ưu VPS 1 core / 2GB RAM

1. **Một process**: `uvicorn --workers 1`. Không Redis/Celery/Postgres/Node.
2. **Concurrency = 1**: tuần tự `download → probe → upload → cleanup`.
3. **Không nạp file vào RAM**: truyền *đường dẫn* cho Telethon; không `read()` file video; không buffer > 8MB.
4. **Không re-encode**: ffmpeg chỉ `-c copy` (+ lệnh thumbnail 1 khung hình). Cấm `libx264`, `libx265`, `-vf` ngoài thumbnail.
5. **Độ ưu tiên thấp**: tiến trình chạy `nice -n 19 ionice -c 3`; subprocess ffmpeg thừa hưởng.
6. **Giới hạn container**: `cpus: "0.6"`, `mem_limit: 512m`, `memswap_limit: 768m`, `pids_limit: 200`.
7. **Kiểm tra ổ cứng trước khi tải** (`need = est*2.1 + DISK_SAFETY_MB`) và **dọn tmp trong `finally`**.
8. **SSE nhẹ**: tối đa 5 client, queue 200, throttle 1 event/giây/job.
9. **Dependency tối thiểu**: chỉ thêm gói khi thật sự cần và ghi lý do. Không `psutil`, không `uvloop`.
10. **Mục tiêu RSS**: idle ≤ 150MB, đang chạy ≤ 300MB.

## 7. Lệnh chạy / test / lint

```bash
# Môi trường dev
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env     # điền giá trị; dev có thể dùng UPLOAD_BACKEND=dummy

# Chạy dev (1 worker, KHÔNG --reload khi test worker)
make dev        # = uvicorn app.main:app --host 127.0.0.1 --port 8080 --workers 1
# Test / lint / format
make test       # = pytest -q
make lint       # = ruff check . && ruff format --check .
make fmt        # = ruff check --fix . && ruff format .
# CLI
python -m app.cli hash-password
python -m app.cli verify-telegram
python -m app.cli check-env
python -m app.cli backup-db
# Docker
make build | make up | make down | make restart | make logs | make ps
make update-ytdlp       # build --no-cache + up -d
```
**Makefile PHẢI có** các target trên: `dev`, `test`, `lint`, `fmt`, `build`, `up`, `down`, `restart`, `logs`, `ps`, `update-ytdlp`, `hash-password`, `verify-telegram`, `backup`.

## 8. Quy trình làm việc cho mỗi phase

1. Đọc prompt phase + các file spec liên quan. Lập kế hoạch ngắn (≤ 10 dòng) rồi làm.
2. Làm **đúng phạm vi** phase; không đụng module của phase sau (trừ stub tối thiểu đã nêu).
3. Viết/chạy test; chạy `make lint` và `make test` — **phải xanh** trước khi báo xong.
4. Tự kiểm tra **Definition of Done** của phase; trả lời cuối cùng gồm: (a) danh sách file đã tạo/sửa, (b) kết quả lệnh kiểm tra, (c) mục DoD đã/chưa đạt, (d) vấn đề cần người quyết định.
5. Commit nhỏ, thông điệp dạng `phase-N: <nội dung>`.

## 9. QUY TẮC TUYỆT ĐỐI (không bao giờ vi phạm)

1. ❌ **Không** chạy >1 job cùng lúc; **không** `--workers > 1`.
2. ❌ **Không** re-encode video (`libx264`, `libx265`, `-c:v` khác `copy`, `-vf` ngoài thumbnail).
3. ❌ **Không** nạp file video vào RAM; **không** `open(...).read()` trên file media.
4. ❌ **Không** để file tạm sót lại: mọi job phải dọn `tmp/job_<id>` trong `finally`; khởi động phải dọn sạch `tmp/`.
5. ❌ **Không** tải khi chưa kiểm tra kích thước ước lượng và dung lượng ổ cứng.
6. ❌ **Không** đăng nhập Telegram bằng tài khoản cá nhân/số điện thoại; chỉ **Bot Token**.
7. ❌ **Không** log hoặc trả qua API: `TG_BOT_TOKEN`, `TG_API_HASH`, `SESSION_SECRET`, nội dung cookies, hash mật khẩu.
8. ❌ **Không** hard-code cấu hình: mọi ngưỡng/đường dẫn qua `Settings` (biến môi trường theo `DEPLOYMENT_AND_OPS.md`).
9. ❌ **Không** SQL ngoài `repo.py`; **không** f-string SQL; **không** đổi tên bảng/cột/endpoint/status/error_code so với spec.
10. ❌ **Không** dùng localStorage-based auth, `|safe` với dữ liệu ngoài, hay `eval/exec`.
11. ❌ **Không** thêm Redis, Celery, Postgres, Node build, WebSocket, hoặc dependency nặng.
12. ❌ **Không** gọi mạng thật (YouTube/Telegram) trong test tự động.
13. ❌ **Không** dùng `shell=True`; subprocess luôn truyền danh sách đối số, có timeout, `stdin=DEVNULL`.
14. ❌ **Không** bỏ qua `FloodWaitError`; **không** `sleep` chặn event loop (dùng `asyncio.sleep`).
15. ❌ **Không** commit `.env`, `data/*`, `tmp/*`, cookies, session Telegram.
16. ❌ **Không** mở rộng sang tính năng "Ngoài MVP" nếu chưa được yêu cầu.
17. ❌ **Không** dùng trong UI: gradient, kính mờ (`backdrop-blur`), emoji, chữ IN HOA, `animate-*`, bóng đổ nặng, bảng màu mặc định của Tailwind, thuật ngữ kỹ thuật thô (`job`, `worker`, mã lỗi in thô) ở mặt người dùng, `window.confirm/alert`. Chi tiết và test: `UI_DESIGN_RULES.md` §2, §9.4.

## 10. Hợp đồng nhanh (tra cứu)

| Hạng mục | Giá trị |
|----------|---------|
| Job status | `pending`, `downloading`, `uploading`, `done`, `failed` |
| Worker state | `idle`, `busy`, `cooldown`, `pausing`, `paused` |
| Pause reason | `USER`, `LOW_DISK`, `YOUTUBE_BLOCKED`, `COOKIES_EXPIRED`, `TELEGRAM_AUTH` |
| Error codes | `VIDEO_UNAVAILABLE`, `AGE_RESTRICTED`, `MEMBERS_ONLY`, `GEO_BLOCKED`, `LIVE_NOT_ARCHIVABLE`, `BOT_DETECTED`, `IP_BLOCKED`, `COOKIES_EXPIRED`, `NO_COMPATIBLE_FORMAT`, `FILE_TOO_LARGE`, `INSUFFICIENT_DISK`, `DOWNLOAD_FAILED`, `MERGE_FAILED`, `PROBE_FAILED`, `UPLOAD_FAILED`, `TELEGRAM_AUTH`, `CANCELLED`, `UNKNOWN` |
| API-level error codes | `UNAUTHORIZED`, `CSRF_ORIGIN_MISMATCH`, `NO_VALID_URL`, `JOB_ACTIVE`, `INVALID_TRANSITION`, `LOW_DISK`, `COOKIES_INVALID`, `SSE_LIMIT`, `NOT_FOUND`, `RATE_LIMITED`, `VALIDATION_ERROR` |
| Bảng DB | `jobs`, `sources`, `job_logs`, `app_state` |
| SSE events | `hello`, `progress`, `job_update`, `stats`, `worker`, `system`, `source_update`, `log` |
| Password hash | `scrypt:<N>:<r>:<p>:<salt_b64url>:<hash_b64url>` (N=16384, r=8, p=1) |
| Caption | tiêu đề + ngày + kênh + link + `#yt_<ID>` (≤ 1024 ký tự) |
| Telegram | `send_file(..., supports_streaming=True, thumb=..., attributes=[DocumentAttributeVideo])`, `flood_sleep_threshold=0` |

## 11. Khi gặp tình huống không có trong spec

- Chọn phương án **tiết kiệm RAM/CPU/disk nhất** và an toàn nhất; ghi quyết định vào `docs/DECISIONS.md` (1–3 dòng/quyết định).
- Nếu việc cần làm có thể vi phạm một "Quy tắc tuyệt đối" → **dừng và hỏi**.
