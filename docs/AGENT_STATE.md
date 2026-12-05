# AGENT_STATE

## 0. Tổng quan
- Cập nhật lần cuối: 2026-12-05T15:13:00.000Z
- Phiên số: 2
- Chế độ: single
- Vị trí hiện tại: Stage F / F.4 (Hoàn tất)
- Trạng thái: DONE
- Gate đã đạt: [G0, G1, G2, G3, G4, G5, G6, G7, Final-Audit]
- Bước kế tiếp (ghi rõ để người/agent khác làm tiếp): Người vận hành thực hiện 6 bước trong `docs/HUMAN_TODO.md` trên VPS Linux.

## 1. Môi trường
| Thành phần | Phiên bản/Trạng thái | Phương án thay thế |
|------------|----------------------|--------------------|
| OS / Shell | Windows / PowerShell 5.1 | Cẩn thận cú pháp PowerShell (không dùng `&&`), chuẩn bị script LF cho Docker/Linux |
| python | Python 3.13.6 (`py -3.12` không có) | Tạo `.venv` bằng Python 3.13 (TECH_STACK §1 hỗ trợ 3.11–3.13); Dockerfile dùng `python:3.12-slim-bookworm` |
| ffmpeg/ffprobe | Không có trên host | Test unit/integration dùng mock & fixture JSON; ghi `UNVERIFIED` ở `HUMAN_TODO.md` |
| deno | Không có trên host | Kiểm tra trong container/VPS sau; ghi `HUMAN_TODO.md` |
| docker | CLI 29.6.2 + Compose v5.3.1 (daemon chưa chạy) | Dùng `docker compose config`; các bước build/up/inspect/measure ghi `UNVERIFIED` ở `HUMAN_TODO.md` |
| git / bash | git 2.48.1, Git Bash `D:\Git\bin\bash.exe` | Dùng `D:\Git\bin\bash.exe` chạy `bash -n` và `scripts/audit.sh` |
| make | Không có trên host | Tạo `Makefile` chuẩn; chạy trực tiếp lệnh `.venv` tương ứng |
| mạng PyPI | HTTP 200 | Cài `requirements-dev.txt` bình thường |

## 2. Tiến độ theo bước
| Bước | Trạng thái | Commit | Lệnh verify + kết quả | Ghi chú |
|------|-----------|--------|-----------------------|---------|
| S0.1–S0.4 | OK | — | Kiểm tra docs + môi trường | Đọc đủ 10 tài liệu + kiểm môi trường |
| S1.1–S1.2 | OK | — | Gate G0 duyệt | Kế hoạch 7 phase + Stage F |
| P1.1 | OK | 8e359ef | `ruff check .` clean; `pytest --collect-only` 0 errors; `telethon 1.46.0`, `yt-dlp 2026.11.23`, `cryptg` OK | Cài đủ `requirements-dev.txt` vào `.venv` |
| P1.2 | OK | d7be09b | `pytest tests/unit/test_config.py` -> 15 passed; `APP_ENV=test get_settings()` OK | Cấu hình & validators đủ theo bảng `.env` |
| P1.3 | OK | 50222e7 | `pytest tests/unit/test_db.py` -> 3 passed; `ruff` clean | Idempotent v1 schema, 4 bảng, 7 index, 1 trigger |
| P1.4 | OK | 4797d7c | `pytest tests/unit/test_errors.py` -> 37 passed; `ruff` clean | Đủ 18 mã lỗi + normalize dấu nháy cong |
| P1.5 | OK | 6259c07 | `pytest tests/unit/test_urls.py` -> 35 passed; `ruff` clean | Đủ FR-03, NFR-15 allowlist, dedup giữ thứ tự |
| P1.6–P1.7 | OK | 9ea1483 | `pytest tests/unit/test_repo.py` -> 7 passed; `ruff` clean | Toàn bộ SQL trong `repo.py`, backoff/claim/recover đúng spec |
| P1.8 | OK | 5fbcfad | `pytest tests/unit/test_events.py` -> 4 passed; `ruff` clean | EventBus (SSE_LIMIT, drop oldest progress), ProgressReporter 5s |
| P1.9 / G1 | OK | f500006 | `ruff` clean; `pytest -q` -> 102 passed; live `uvicorn` `/healthz` 200 OK; SQL chỉ ở `repo.py`/`db.py` | Gate G1 đạt toàn bộ DoD Phase 1 |
| P2.1 | OK | dd2c5ba | `pytest -k "cleanup or system"` -> 2 passed; `ruff` clean | `cleanup.py` và `system.py` đầy đủ |
| P2.2 | OK | 772f301 | `pytest tests/unit/test_format_selection.py` -> 6 passed; `ruff` clean | `choose_format()` thuần với 6 kịch bản fixture |
| P2.3 | OK | 4c82b86 | `pytest -k "downloader or format_selection"` -> 11 passed; `ruff` clean | `fetch_info`, `validate_info`, `download` + guards + cookies copy |
| P2.4–P2.5 | OK | ea149d4 | `pytest tests/unit/test_caption.py tests/unit/test_media_parse.py tests/unit/test_dummy_uploader.py` -> 7 passed; `ruff` clean | `media.py` (`-c copy`, thumbnail, caption ≤ 1024), `Uploader` Protocol, `DummyUploader` |
| P2.6 | OK | 864656d | `pytest tests/unit/test_extractor.py` -> 1 passed; `ruff` clean | Lô 200, bỏ tab thiếu bằng warn, `source_update` SSE |
| P2.7 | OK | b84f682 | `pytest tests/integration/test_worker_pipeline.py` -> 2 passed; `ruff` clean | Pipeline sequential, `finally` shield cleanup, cancel vs shutdown |
| P2.8–P2.9 / G2 | OK | 79e2475 | `ruff` clean; `pytest -q` -> 128 passed; grep `libx264\|shell=True` rỗng | Gate G2 đạt; sửa `db.transaction()` khóa per-connection chống race |
| P3.1–P3.4 | OK | 1626adf | `pytest tests/unit/test_uploader.py` -> 4 passed; `ruff` clean | `TelegramUploader` (path str, streaming, FloodWait, retry 5/15/45s, links) |
| P3.5–P3.6 / G3 | OK | e5fa963 | `ruff` clean; `pytest -q` -> 134 passed; `cli check-env` & `verify-telegram` OK | Gate G3 đạt; `TELEGRAM_AUTH` auto-pause, CLI sạch |
| P4.1 | OK | 26f922e | `pytest tests/unit/test_auth.py` -> 2 passed; `ruff` clean | scrypt `16384:8:1`, `require_auth`, `/login`, `/logout`, CLI `hash-password` |
| P4.2–P4.7 / G4 | OK | 656e677 | `ruff` clean; `pytest -q` -> 141 passed (test_api 3 passed, test_sse 2 passed) | Đủ toàn bộ REST API §4–§5 và SSE `/api/events` + `SystemSampler` |
| P5.1–P5.2 | OK | 87be3a5 | `pytest tests/unit/test_ui_copy.py` -> 2 passed; `ruff` clean | Lượt 1 (`D-002`) + `ui_copy.py` đủ 18 mã lỗi, 5/5/7 nhãn |
| P5.3–P5.8 / G5 | OK | d5a9738 | `ruff` clean; `pytest -q` -> 146 passed (`test_ui_rules` 2 passed, `test_pages` 1 passed); `app.js` 279 dòng | Gate G5 đạt; P5.8 kiểm bằng mắt: chưa kiểm tra bằng mắt (`HUMAN_TODO` #6) |
| P6.1 | OK | 8033d08 | `pytest tests/integration/test_security.py` -> 2 passed; `ruff` clean | Rate limit 429, CSRF 403, security headers, không lộ secret |
| P6.2–P6.3 | OK | 3ea4759 | `pytest -k "recovery or lifespan or cli"` -> 8 passed; `ruff` clean | Recovery downloading/uploading, `quick_check`, `backup-db` giữ 7 bản |
| P6.4–P6.6 / G6 | OK / UNVERIFIED (Docker runtime) | 869a44a | `docker compose config -q` exit 0; `bash -n` 3 scripts OK; `pytest -q` -> 152 passed; `ruff` clean | Docker build/up/inspect/smoke_test ghi `UNVERIFIED` vì daemon chưa chạy (`HUMAN_TODO` #5) |
| P7.1–P7.6 / G7 | OK / UNVERIFIED (Docker + thực tế) | 1ca9821 | `ruff` clean (62 files); `pytest -q --cov=app` -> 157 passed (**88%** tổng); `audit.sh` exit 0 (`7/7` xanh) | Hoàn tất `VERIFICATION.md`, `test_e2e.py`, `test_route_auth.py`, `test_disk_limits.py`, `audit.sh`, `measure.sh`, `requirements.lock`; sửa race `_wake.clear()` ở `WorkerManager` + cleanup trước `mark_done` |
| Stage F / F.1–F.4 | OK / UNVERIFIED (Docker + thực tế) | 1ee583a + pending | `ruff` clean; `pytest -q --cov=app` -> 159 passed (**88%** tổng, 2927 Stmts); `audit.sh` exit 0 | Kiểm toán 8 trục trong `docs/FINAL_AUDIT.md`; sửa 3 phát hiện `AUD-001` (tắt `/openapi.json` ở prod), `AUD-002` (`chmod 0700/0600` `data/`/`archiver.db`), `AUD-003` (guard hủy sau `mark_done`) |

## 3. Nhật ký quyết định
| ID | Bước | Bối cảnh | Phương án | Chọn | Lý do | Tác động | Đảo ngược được |
| D-001 | P2.8 | `aiosqlite.Connection` chia sẻ giữa worker/pipeline/API gây race `BEGIN IMMEDIATE` | Để caller tự lock vs lock trong `db.transaction()` | Per-connection `asyncio.Lock` + `ContextVar` trong `db.py` | Ngăn `OperationalError: cannot start a transaction within a transaction`, vẫn hỗ trợ reentrant | Toàn bộ DB | có |

## 4. Giả định (A-xxx), Rủi ro (R-xxx), Vấn đề chặn (B-xxx)
| ID | Mô tả | Trạng thái | Hướng xử lý |
|----|-------|-----------|-------------|
| R-001 | Thiếu `ffmpeg`/`deno`/Docker daemon trên máy Windows dev | Đang theo dõi | Mock + fixture cho CI/test; đánh dấu `UNVERIFIED` và ghi `HUMAN_TODO.md` |

## 5. Báo cáo phase
### Stage F (Final Audit)
- File chính: `docs/FINAL_AUDIT.md`, `docs/VERIFICATION.md`, `app/main.py`, `app/db.py`, `app/worker/pipeline.py`, `tests/integration/test_security.py`, `tests/integration/test_worker_pipeline.py`.
- Phát hiện đã sửa (`1ee583a`): `AUD-001` (Major — tắt `/openapi.json` khi `APP_ENV=production`), `AUD-002` (Minor — ép quyền `0700`/`0600` cho `data_dir` & `archiver.db`), `AUD-003` (Major — bảo vệ hủy sau `mark_done` tránh `INVALID_TRANSITION`).
- Phán quyết: `PASS WITH UNVERIFIED HOST/EXTERNAL ITEMS` (`0` Blocker/Major/Minor còn lại; `159 passed`, `88%` coverage, `audit.sh` exit 0; mục runtime Docker & Telegram/YouTube/UI trực quan ở `docs/HUMAN_TODO.md`).

### Phase 7 (Gate G7)
- File chính: `tests/unit/test_route_auth.py`, `tests/unit/test_media_parse.py`, `tests/integration/test_disk_limits.py`, `tests/integration/test_e2e.py`, `scripts/audit.sh`, `scripts/measure.sh`, `app/worker/manager.py`, `app/worker/pipeline.py`, `requirements.lock`, `README.md`, `docs/VERIFICATION.md`.
- DoD: [x] `ruff check .` & `ruff format --check .` sạch; [x] `pytest -q --cov=app` -> 157 passed, **88%** tổng coverage (mọi module trọng tâm `urls` 98%, `errors` 95%, `repo` 96%, `downloader` 84%, `media` 88%, `auth` 95% đều ≥ 70%); [x] `scripts/audit.sh` exit 0 (`AUDIT PASSED.`, 7/7 bước xanh); [x] `test_e2e.py` (10 jobs ưu tiên/hủy/tạm dừng/thử lại/khởi động lại, `max_active <= 1`, `tmp/` rỗng); [x] `test_disk_limits.py` (`INSUFFICIENT_DISK` + `LOW_DISK` + `409`); [x] `test_route_auth.py` (100% route ngoài `/healthz`, `/login`, docs đều có `require_auth`); [x] `VERIFICATION.md` phủ `AC-01`..`AC-25`; [ ] `scripts/measure.sh` / Docker stats / test 1→3→20 video / duyệt UI bằng mắt (`UNVERIFIED` -> `HUMAN_TODO.md` #5, #6).
- Vấn đề cần người quyết: Không có.

### Phase 6 (Gate G6)
- File chính: `app/auth.py`, `app/routers/auth.py`, `app/main.py`, `app/cli.py`, `Dockerfile`, `docker-compose.yml`, `scripts/{entrypoint.sh,backup_db.sh,smoke_test.sh}`, `deploy/*.example`, `README.md`, `tests/integration/{test_security.py,test_recovery.py,test_lifespan.py}`, `tests/unit/test_cli.py`.
- DoD: [x] `ruff` sạch + `pytest -q` 152 passed; [x] rate-limit 6 lần → 429, CSRF Origin lạ → 403, security headers + không log secret; [x] test `kill -9` recovery & `quick_check` fail log `CRITICAL`; [x] `backup-db` giữ 7 bản; [x] `docker compose config` exit 0, `bash -n scripts/*.sh` sạch; [ ] `docker compose build/up/inspect/smoke_test.sh` (`UNVERIFIED` vì Docker daemon chưa chạy trên Windows -> `HUMAN_TODO.md` #5).
- Vấn đề cần người quyết: Chạy Docker build & smoke test trên VPS Linux (`HUMAN_TODO.md` #5).

### Phase 5 (Gate G5)
- File chính: `app/ui_copy.py`, `app/routers/pages.py`, `app/templates/base.html`, `app/templates/login.html`, `app/templates/index.html`, `app/templates/partials/{macros,stats,jobs_table,job_detail}.html`, `app/static/app.js`, `app/main.py`, `tests/unit/test_ui_copy.py`, `tests/unit/test_ui_rules.py`, `tests/integration/test_pages.py`.
- DoD: [x] `ruff` sạch + `pytest -q` 146 passed; [x] `test_ui_copy` & `test_ui_rules` xanh (không màu Tailwind mặc định, không emoji/gradient/kính mờ/IN HOA/`animate-*`/`|safe`/thuật ngữ thô/`<14px`, tương phản WCAG đạt ≥4,5:1 và ≥3,0:1); [x] `app.js` 279 dòng ≤ 300; [x] `test_pages` kiểm auth 303, 7 DOM ID, escape XSS, khối lỗi thân thiện; [ ] P5.8 kiểm bằng mắt ở 1280px/390px: **chưa kiểm tra bằng mắt** (ghi vào `HUMAN_TODO.md` #6).
- Vấn đề cần người quyết: Không có.

### Phase 4 (Gate G4)
- File chính: `app/auth.py`, `app/routers/auth.py`, `app/routers/jobs.py`, `app/routers/worker.py`, `app/routers/system.py`, `app/routers/settings.py`, `app/routers/events.py`, `app/main.py`, `tests/integration/test_api.py`, `tests/integration/test_sse.py`.
- DoD: [x] `ruff` sạch + `pytest -q` 141 passed; [x] toàn bộ endpoint `DATABASE_AND_API.md` §4 (trừ `/ui/*` Phase 5) hoạt động đúng status/payload; [x] AC-01..AC-11, AC-16, AC-17 có test tự động xanh; [x] `DELETE` active → 409 `JOB_ACTIVE`, `cancel` non-active → 409 `INVALID_TRANSITION`; [x] SSE tối đa 5 client, client thứ 6 nhận 503 `SSE_LIMIT`, `hello` + `: ping` + `progress`; [x] `GET/PUT /api/settings/cookies` không lộ nội dung cookies.
- Vấn đề cần người quyết: Không có.

### Phase 3 (Gate G3)
- File chính: `app/worker/uploader.py`, `app/main.py`, `app/cli.py`, `tests/unit/test_uploader.py`, `tests/integration/test_telegram_auth.py`.
- DoD: [x] `ruff` sạch + `pytest -q` 134 passed; [x] `UPLOAD_BACKEND=dummy` mọi test Phase 2 xanh; [x] `FakeClient` nhận `file` là đường dẫn `str`, `supports_streaming=True`, `DocumentAttributeVideo`, `thumb` đường dẫn, `part_size_kb=512`; [x] FloodWait phát `job_update` (`phase_detail='flood_wait'`, `wait_until`) và sleep không vượt `TG_MAX_FLOOD_RETRIES`; [x] `TELEGRAM_AUTH` auto-pause worker, job về `pending`; [x] `cli check-env` & `verify-telegram` chạy sạch; [ ] `verify-telegram` + upload thật với token thật (`UNVERIFIED` -> `HUMAN_TODO.md`).
- Vấn đề cần người quyết: Không có.

### Phase 2 (Gate G2)
- File chính: `app/worker/cleanup.py`, `app/system.py`, `app/worker/downloader.py`, `app/worker/media.py`, `app/worker/uploader.py`, `app/worker/dummy_uploader.py`, `app/worker/extractor.py`, `app/worker/pipeline.py`, `app/worker/manager.py`, `app/main.py`.
- DoD: [x] `ruff` sạch + `pytest -q` 128 passed; [x] `choose_format` đạt 6 kịch bản fixture; [x] pipeline `DummyUploader` pending→done và dọn `tmp/` kể cả lỗi/cancel; [x] backoff 60/120s, circuit breaker `YOUTUBE_BLOCKED`, `LOW_DISK` pause; [x] pause graceful + bền qua restart; [x] grep `libx264|libx265|shell=True` rỗng; [ ] mạng thật + `UPLOAD_BACKEND=dummy` (cấm mạng thật trong CI -> `UNVERIFIED` ở `HUMAN_TODO.md`).
- Vấn đề cần người quyết: Không có.

### Phase 1 (Gate G1)
- File chính: `app/config.py`, `app/db.py`, `app/errors.py`, `app/urls.py`, `app/repo.py`, `app/schemas.py`, `app/events.py`, `app/main.py`, `app/worker/cleanup.py`.
- DoD: [x] `ruff` sạch + `pytest -q` 102 passed; [x] `get_settings()` với `.env.example` (`APP_ENV=test`); [x] `init_db()` 4 bảng, 7 index, 1 trigger, `user_version=1`, idempotent; [x] dedup enqueue; [x] atomic claim + backoff 60/120s; [x] `recover_jobs` không tăng attempts; [x] live `uvicorn` `/healthz` `{"status":"ok"}`; [x] không f-string SQL, SQL chỉ ở `repo.py`/`db.py`.
- Vấn đề cần người quyết: Không có.
- Hợp đồng: job status (`pending`, `downloading`, `uploading`, `done`, `failed`), worker state (`idle`, `busy`, `cooldown`, `pausing`, `paused`), pause reason (`USER`, `LOW_DISK`, `YOUTUBE_BLOCKED`, `COOKIES_EXPIRED`, `TELEGRAM_AUTH`), bảng (`jobs`, `sources`, `job_logs`, `app_state`), token UI từ `UI_DESIGN_RULES.md`.
- 8 điểm lệch spec đã ghi vào `docs/SPEC_ISSUES.md`.

## 6. UNVERIFIED (đối chiếu với HUMAN_TODO.md)
| Mục | Lý do chưa kiểm | Cách người kiểm |
|-----|-----------------|-----------------|
| `ffmpeg`/`ffprobe`/`deno` thật | Không có trên máy Windows dev | Kiểm tra trong Docker container hoặc VPS Linux |
| `docker compose build/up/inspect/measure.sh` | Docker daemon không chạy trên máy dev | Chạy trên VPS Linux hoặc bật Docker Desktop |
| Telegram thật & YouTube thật | Không có token/cookies thật và bị cấm trong CI | Chạy `verify-telegram` + test 1 → 3 → 20 video |
