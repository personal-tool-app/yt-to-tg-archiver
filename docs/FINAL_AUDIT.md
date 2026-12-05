# FINAL_AUDIT — Báo cáo kiểm toán độc lập (Stage F)

> Kiểm toán hoài nghi theo 8 trục trước bàn giao cho hệ thống **YT-to-TG Archiver** trên commit `1ee583a` (sau khi khắc phục toàn bộ phát hiện `AUD-001`..`AUD-003`). Mọi kết quả chỉ dựa trên mã nguồn đọc thực tế và kết quả lệnh chạy thực tế; các mục không thể chạy do thiếu Docker daemon, binary `ffmpeg`/`deno`, token/cookies thật hoặc trình duyệt trực quan được ghi rõ là `UNVERIFIED`.

## 1. Phạm vi & kết quả lệnh xác minh cuối sau bản vá

| Lệnh | Kết quả thực tế | Trạng thái |
|------|-----------------|------------|
| `.venv\Scripts\ruff.exe check .` | `All checks passed!` (exit 0) | `PASS` |
| `.venv\Scripts\ruff.exe format --check .` | `62 files already formatted` (exit 0) | `PASS` |
| `.venv\Scripts\pytest.exe -q --cov=app --cov-report=term-missing` | `159 passed, 1 warning in 18.47s` · `2927 Stmts`, `351 Miss`, **`88%`** coverage | `PASS` |
| `& "D:\Git\bin\bash.exe" scripts/audit.sh` | `AUDIT PASSED.` (exit 0, 7/7 bước kiểm tra tĩnh & unit UI/auth xanh) | `PASS` |
| `& "D:\Git\bin\bash.exe" -n scripts/*.sh` | exit 0 trên 5 script shell LF | `PASS` |
| `docker compose build/up/inspect`, `scripts/smoke_test.sh`, `scripts/measure.sh` | Docker daemon không chạy trên host Windows dev; thiếu `ffmpeg`/`deno` trên host | `UNVERIFIED` (xem [HUMAN_TODO.md](HUMAN_TODO.md) #5) |
| Kiểm thử YouTube / Telegram thật & duyệt UI bằng mắt (`1280px` / `390px`) | Bị cấm trong CI và thiếu token/cookies thật / trình duyệt | `UNVERIFIED` (xem [HUMAN_TODO.md](HUMAN_TODO.md) #3, #4, #6) |

## 2. Đánh giá theo 8 trục kiểm toán

| Trục | Nội dung kiểm tra | Kết quả | Bằng chứng chính |
|------|-------------------|---------|------------------|
| **1. Khớp đặc tả (Spec conformance)** | 4 bảng DB (`sources`, `jobs`, `job_logs`, `app_state`), 7 index, 1 trigger; 18 `error_code`; 5 job status; 5 worker state; 5 pause reason; 8 SSE events; REST API & `/ui/*`; `.env` & `Makefile` | `PASS` | `app/db.py`, `app/errors.py`, `app/repo.py`, `app/routers/*.py`, `Makefile`, [SPEC_ISSUES.md](SPEC_ISSUES.md) |
| **2. 17 Quy tắc tuyệt đối (`AGENTS.md` §9)** | Concurrency = 1, `--workers 1`, không re-encode (`libx264`/`libx265`), không `shell=True`, không `eval`/`exec`, không `\|safe`, không `print(` ngoài `cli.py`, không f-string SQL, SQL chỉ ở `repo.py`/`db.py`, không `.read()` file video, truyền `str(video_path)` cho Telethon `send_file`, `flood_sleep_threshold=0`, dọn `tmp/job_<id>` trước `mark_done` và trong `finally` | `PASS` | `scripts/audit.sh` (`AUDIT PASSED.`), `app/worker/downloader.py`, `app/worker/uploader.py`, `app/worker/pipeline.py` |
| **3. Tài nguyên VPS (`1 vCPU / ~1GB RAM`)** | `Dockerfile` (`python:3.12-slim-bookworm`, static `ffmpeg`/`ffprobe` + `deno`, UID 1000 `app`); `docker-compose.yml` (`cpus: "0.6"`, `cpu_shares: 256`, `mem_limit: 512m`, `memswap_limit: 768m`, `pids_limit: 200`, `init: true`, `stop_grace_period: 60s`); `entrypoint.sh` (`nice -n 19 ionice -c 3`, `--workers 1 --no-access-log`) | `PASS` (tĩnh) / `UNVERIFIED` (runtime) | `Dockerfile`, `docker-compose.yml`, `scripts/entrypoint.sh`, `scripts/measure.sh` |
| **4. Tin cậy & tự phục hồi** | Startup: `PRAGMA quick_check` lỗi → log `CRITICAL` + dừng không xóa DB (`SPEC-04`); `wipe_tmp`, `recover_jobs` không tăng `attempts`; `TELEGRAM_AUTH` auto-pause vẫn lên `/healthz`; pre-claim `LOW_DISK` + mid-download `DISK_HARD_STOP_MB`; `YT_BLOCK_THRESHOLD=3` circuit breaker; bảo vệ race `_wake` (`WorkerManager`) & hủy sau `mark_done` (`AUD-003`) | `PASS` | `tests/integration/test_recovery.py`, `test_lifespan.py`, `test_disk_limits.py`, `test_telegram_auth.py`, `test_worker_pipeline.py` |
| **5. Bảo mật** | `scrypt` (`16384:8:1`) + `hmac.compare_digest` cả user/password + ~300ms delay; rate limit 5 lần/15 phút/IP (`X-Forwarded-For` chỉ tin `127.0.0.1`/`::1`); CSRF Origin/Host check; `nosniff`, `DENY`, `same-origin`, `no-store`; cookie `HttpOnly`, `SameSite=Strict`; mọi route ngoài `/healthz`, `/login`, docs đều `require_auth`; tắt `/docs` và `/openapi.json` ở `production` (`AUD-001`); quyền `0700`/`0600` (`AUD-002`) | `PASS` | `tests/integration/test_security.py`, `tests/unit/test_auth.py`, `tests/unit/test_route_auth.py` |
| **6. Chất lượng kiểm thử** | 159 test xanh, 0 test skip, không gọi mạng thật trong suite (`-m "not network"`), không assertion rỗng; coverage tổng `88%` (core `urls` 98%, `errors` 95%, `repo` 96%, `downloader` 84%, `media` 88%, `auth` 95%) | `PASS` | `pytest -q --cov=app`, [VERIFICATION.md](VERIFICATION.md) |
| **7. Giao diện & trải nghiệm (`UI_DESIGN_RULES.md`)** | `app/ui_copy.py` nguồn câu chữ duy nhất (18 mã lỗi, 5/5/7 nhãn); không emoji/gradient/`backdrop-blur`/`uppercase`/`animate-*`/màu Tailwind mặc định/thuật ngữ thô/`\|safe`/chữ `<14px`; `app/static/app.js` `279` dòng (≤ 300); SVG icon nằm trong allowlist `macros.html` | `PASS` (tĩnh) / `UNVERIFIED` (bằng mắt) | `tests/unit/test_ui_copy.py`, `tests/unit/test_ui_rules.py`, `tests/integration/test_pages.py` |
| **8. Docker / Ops / Tài liệu** | `deploy/{nginx.conf,Caddyfile,yt-tg-archiver.service}.example`, `.dockerignore` loại `.env/data/tmp/.git/tests`, `.gitignore` bảo vệ file nhạy cảm, `README.md`, `requirements.lock`, `DECISIONS.md`, `SPEC_ISSUES.md`, `VERIFICATION.md`, `HUMAN_TODO.md` | `PASS` (tĩnh) / `UNVERIFIED` (Docker runtime) | `README.md`, `Makefile`, `deploy/*.example`, `scripts/*.sh` |

## 3. Bảng phát hiện kiểm toán & trạng thái xử lý

| ID | Trục | Mức độ | Vị trí | Bằng chứng & Tác động | Khắc phục tối thiểu | Trạng thái |
|----|------|--------|--------|-----------------------|---------------------|------------|
| `AUD-001` | 5 (Bảo mật) | `Major` | `app/main.py:165-170` | `FastAPI(..., docs_url=None if cfg.app_env == "production" else "/docs")` nhưng bỏ sót `openapi_url`, khiến `GET /openapi.json` vẫn trả `200` không cần auth ở môi trường `production` (đã xác nhận bằng test thất bại trước khi sửa). | Thêm `openapi_url=None if cfg.app_env == "production" else "/openapi.json"` + regression test `test_production_disables_openapi_and_docs`. | **FIXED** (`1ee583a`, test xanh) |
| `AUD-002` | 5 (Bảo mật) | `Minor` | `app/main.py:77`, `app/db.py:135` | `cookies.txt` và Telethon `.session` đã đặt `0600`, nhưng thư mục `data/` và tệp `archiver.db` khi khởi tạo chưa ép `os.chmod(..., 0o700)` / `0o600` trên POSIX. | Gọi `os.chmod(cfg.data_dir, 0o700)` trong `lifespan()` và `os.chmod(db_path, 0o600)` trong `db.connect()`. | **FIXED** (`1ee583a`) |
| `AUD-003` | 4 (Tin cậy) | `Major` | `app/worker/pipeline.py:253-267` | Nếu tác vụ hủy (`CancelledError`, ví dụ tắt app đúng mili-giây sau `repo.mark_done`) xảy ra trong lúc ghi log/SSE ngay sau `mark_done`, khối `except asyncio.CancelledError` gọi `requeue_active_after_interrupt` → lỗi `409 INVALID_TRANSITION ('done' -> 'pending')` (bắt gặp khi chạy `test_recovery.py`). | Kiểm tra trạng thái hiện tại trong DB: nếu đã là `'done'` thì phát `job_update`/`stats` và trả `JobOutcome(status="done")` thay vì hoàn tác trạng thái; thêm regression test `test_cancel_after_mark_done_preserves_done_status`. | **FIXED** (`1ee583a`, test xanh) |
| `AUD-OBS-1` | 3, 7, 8 | `Info` (Môi trường) | Host Windows dev | Không thể chạy live Docker build/run/measure, `ffmpeg`/`deno` thật, YouTube/Telegram thật, hoặc duyệt UI trực quan trên trình duyệt tại máy hiện tại. | Ghi đầy đủ thành mục `UNVERIFIED` và checklist thực hiện tại [HUMAN_TODO.md](HUMAN_TODO.md) #1–#6 và [VERIFICATION.md](VERIFICATION.md) §5. | **DOCUMENTED** (`HUMAN_TODO.md`) |

## 4. Kết luận kiểm toán (Verdict)

- **Phán quyết:** **`PASS WITH UNVERIFIED HOST/EXTERNAL ITEMS`**
- **Tổng hợp lỗi tồn đọng:** `0` Blocker · `0` Major · `0` Minor chưa khắc phục trong mã nguồn.
- **Điều kiện trước khi vận hành production:** Hoàn tất 6 bước thủ công trong [HUMAN_TODO.md](HUMAN_TODO.md) (điền `.env`, tạo hash mật khẩu, chạy `verify-telegram`, dựng Docker Compose trên VPS Linux, đo RSS/CPU bằng `scripts/measure.sh`, test `1 → 3 → 20` video & `kill -9`, duyệt giao diện ở `1280px` & `390px`).
