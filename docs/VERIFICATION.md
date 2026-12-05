# VERIFICATION — Ma trận kiểm chứng YT-to-TG Archiver

> Tài liệu này ghi nhận kết quả kiểm chứng tự động (offline / CI-safe với `UPLOAD_BACKEND=dummy`, `APP_ENV=test`, fake `yt-dlp` và fake subprocess/Telethon) và các hạng mục **UNVERIFIED** đòi hỏi Docker Linux + dịch vụ YouTube/Telegram thật (liệt kê tại [HUMAN_TODO.md](HUMAN_TODO.md)). Không có hạng mục nào chưa chạy thực tế được ghi là PASS.

## 1. Tổng hợp lệnh kiểm chứng đã chạy

| Hạng mục | Lệnh thực thi | Kết quả quan sát thực tế | Trạng thái |
|----------|---------------|--------------------------|------------|
| Lint (`ruff`) | `.venv\Scripts\ruff.exe check .` | `All checks passed!` (exit 0) | `PASS` |
| Format (`ruff`) | `.venv\Scripts\ruff.exe format --check .` | `62 files already formatted` (exit 0) | `PASS` |
| Test Suite + Coverage | `.venv\Scripts\pytest.exe -q --cov=app --cov-report=term-missing` | `157 passed, 1 warning in 17.04s` · Tổng `2913 Stmts`, `345 Miss`, **`88%`** coverage (`-m "not network"` mặc định trong `pyproject.toml`) | `PASS` |
| Audit Quy tắc tuyệt đối | `& "D:\Git\bin\bash.exe" scripts/audit.sh` | `AUDIT PASSED.` (exit 0, 7/7 bước xanh, 5/5 test UI/auth xanh) | `PASS` |
| Shell syntax | `& "D:\Git\bin\bash.exe" -n scripts/*.sh` | exit 0 (`entrypoint.sh`, `backup_db.sh`, `smoke_test.sh`, `audit.sh`, `measure.sh`) | `PASS` |
| Compose schema | `docker compose config -q` | exit 0 (kiểm tra cấu hình YAML với `.env` tạm) | `PASS` |
| Quét ngoại lệ UI template | `Select-String -Path app\templates\**\*.html,... 'gradient\|backdrop\|uppercase\|animate-\|font-mono'` | Chỉ thấy `font-mono` tại `job_detail.html:84` và `job_detail.html:101` (khối gấp "Thông tin kỹ thuật" & nhật ký — hợp lệ theo `UI_DESIGN_RULES.md` §3.2) | `PASS` |
| Docker build/run/measure | `docker compose build`, `docker compose up -d`, `docker inspect`, `scripts/smoke_test.sh`, `scripts/measure.sh` | Chưa chạy được trên máy host (Docker daemon chưa bật; thiếu `ffmpeg`/`ffprobe`/`deno` trên host Windows) | `UNVERIFIED` |
| Kiểm thử YouTube / Telegram / UI trực quan thật | `verify-telegram`, upload 1→3→20 video thật, `kill -9` container, kiểm tra UI ở `1280px`/`390px` bằng mắt | Chưa chạy được (thiếu token bot Telegram thật, cookies, và trình duyệt trực quan) | `UNVERIFIED` |

## 2. Độ phủ code (`pytest --cov=app`) theo module trọng tâm

Mục tiêu `SRS.md` NFR-21 / Phase 7: ≥ 70% cho `urls`, `errors`, `repo`, format selection (`downloader.py`), `build_caption` (`media.py`), và `auth`.

| Module | Stmts | Miss | Coverage quan sát | Đạt ngưỡng ≥ 70%? |
|--------|------:|-----:|------------------:|-------------------|
| `app/urls.py` | 87 | 2 | **98%** | Đạt |
| `app/errors.py` | 61 | 3 | **95%** | Đạt |
| `app/repo.py` | 278 | 10 | **96%** | Đạt |
| `app/worker/downloader.py` | 295 | 46 | **84%** | Đạt |
| `app/worker/media.py` | 109 | 13 | **88%** | Đạt |
| `app/auth.py` | 91 | 5 | **95%** | Đạt |
| `app/ui_copy.py` | 15 | 0 | **100%** | Đạt |
| `app/db.py` | 64 | 0 | **100%** | Đạt |
| `app/schemas.py` | 142 | 0 | **100%** | Đạt |
| **Toàn bộ `app/`** | **2913** | **345** | **88%** | Đạt |

## 3. Ma trận truy vết Acceptance Criteria (`AC-01` .. `AC-25`)

| AC | Mô tả tóm tắt (`BUSINESS_ANALYSIS.md` §5) | Liên quan FR/NFR | Tệp test / Bằng chứng kiểm chứng | Kết quả (Môi trường test) | Kiểm chứng thực tế / Ghi chú |
|----|-----------------------------------------|------------------|----------------------------------|---------------------------|-------------------------------|
| `AC-01` | Dán nhiều URL video hợp lệ → tạo job `pending`, trả `videos.added` | `FR-01` | `tests/integration/test_api.py`, `tests/integration/test_e2e.py` | `PASS` | Đã kiểm chứng API + DB |
| `AC-02` | URL channel/playlist → tạo `source status='resolving'`, extract nền, SSE `source_update` | `FR-02`, `FR-06` | `tests/unit/test_extractor.py`, `tests/integration/test_api.py`, `tests/integration/test_sse.py` | `PASS` | Mock yt-dlp `extract_flat='in_playlist'` |
| `AC-03` | Chuẩn hóa URL biến thể (`youtu.be`, `shorts`, bỏ `list/t/si`) | `FR-03`, `NFR-15` | `tests/unit/test_urls.py` (35 cases) | `PASS` | Pure unit test không mạng |
| `AC-04` | Chống trùng `youtube_video_id` trả `duplicates` + `existing[]` | `FR-04` | `tests/unit/test_repo.py`, `tests/integration/test_api.py` | `PASS` | `UNIQUE` + `ON CONFLICT DO NOTHING` |
| `AC-05` | Mixed batch (mới + trùng + rác) trả `added/duplicates/invalid_lines` | `FR-01`, `FR-05` | `tests/unit/test_urls.py`, `tests/integration/test_api.py` | `PASS` | Không gọi mạng lúc enqueue |
| `AC-06` | Lọc theo `status`, tìm kiếm `q`, phân trang `limit`/`offset` | `FR-10` | `tests/unit/test_repo.py`, `tests/integration/test_api.py`, `tests/integration/test_pages.py` | `PASS` | — |
| `AC-07` | Stats cards khớp DB và phát SSE `stats` | `FR-11` | `tests/unit/test_repo.py`, `tests/integration/test_sse.py`, `tests/integration/test_e2e.py` | `PASS` | Live ASGI + ephemeral uvicorn SSE |
| `AC-08` | Graceful Pause (`pausing` → `paused`), không claim job mới, bền qua restart | `FR-12`, `EC-15`, `EC-17` | `tests/integration/test_worker_manager.py`, `tests/integration/test_e2e.py` | `PASS` | Kiểm tra bền `app_state.worker_paused` |
| `AC-09` | Retry 1 job / Retry tất cả (`attempts=0`, xóa lỗi, `next_attempt_at=NULL`) | `FR-13` | `tests/unit/test_repo.py`, `tests/integration/test_api.py`, `tests/integration/test_e2e.py` | `PASS` | Mọi job `failed` đều retry được |
| `AC-10` | Cancel job đang chạy → `CANCELLED`, xóa `tmp/`; DELETE job active → `409 JOB_ACTIVE` | `FR-14`, `FR-37` | `tests/integration/test_api.py`, `tests/integration/test_worker_manager.py`, `tests/integration/test_e2e.py` | `PASS` | Mock download/upload cancel-safe |
| `AC-11` | Chi tiết job hiển thị ≥ 20 dòng `job_logs` gần nhất, mới nhất trước | `FR-18` | `tests/unit/test_repo.py`, `tests/integration/test_pages.py` | `PASS` | Giới hạn 200 dòng/job |
| `AC-12` | SSE `progress` throttle 1 lần/giây, % + speed; idle không phát | `FR-15`, `FR-19` | `tests/unit/test_events.py`, `tests/integration/test_sse.py` | `PASS` | Queue 200, max 5 client |
| `AC-13` | Event `system` cập nhật định kỳ ổ cứng/RSS/load; cảnh báo `< MIN_FREE_DISK_MB` | `FR-16` | `tests/unit/test_cleanup_system.py`, `tests/integration/test_api.py`, `tests/unit/test_ui_rules.py` | `PASS` | UI đổi màu cảnh báo ở `app/static/app.js` + `partials/stats.html` |
| `AC-14` | Job `done` lưu `telegram_chat_id`, `telegram_message_id`, `telegram_link` | `FR-17`, `FR-29` | `tests/unit/test_uploader.py`, `tests/integration/test_worker_pipeline.py` | `PASS` (mocked) / `UNVERIFIED` (Telegram thật) | Cần test thật theo [HUMAN_TODO.md](HUMAN_TODO.md) #3, #6 |
| `AC-15` | `FloodWaitError` đặt `phase_detail='flood_wait'`, `wait_until`; auto-pause có `pause_reason` tiếng Việt | `FR-31`, `FR-35`, `EC-03` | `tests/unit/test_uploader.py`, `tests/unit/test_ui_copy.py`, `tests/integration/test_worker_manager.py` | `PASS` | Mock Telethon `FloodWaitError` |
| `AC-16` | Auth bắt buộc mọi route (trừ `/login`, `/healthz`); sai 5 lần/15p/IP → `429`; CSRF Origin; không lộ secret | `FR-20`, `FR-22`, `NFR-11`, `NFR-12` | `tests/unit/test_auth.py`, `tests/unit/test_route_auth.py`, `tests/integration/test_security.py`, `tests/integration/test_healthz.py` | `PASS` | Đã duyệt toàn bộ `app.routes` |
| `AC-17` | `PUT /api/settings/cookies` sai → `422 COOKIES_INVALID`; đúng → `0600` + metadata | `FR-21`, `NFR-13` | `tests/integration/test_api.py`, `tests/unit/test_cleanup_system.py` | `PASS` | Netscape parser + chmod/metadata |
| `AC-18` | Phục hồi sau sự cố: `downloading`/`uploading` → `pending` không tăng `attempts`, `tmp/` rỗng | `FR-30`, `NFR-17`, `EC-04` | `tests/integration/test_recovery.py`, `tests/integration/test_lifespan.py`, `tests/integration/test_e2e.py` | `PASS` (giả lập) / `UNVERIFIED` (`docker kill -9` thật) | Cần test `kill -9` container theo [HUMAN_TODO.md](HUMAN_TODO.md) #6 |
| `AC-19` | RSS app idle ≤ 150MB, chạy ≤ 300MB (đỉnh ≤ 450MB), container `mem_limit: 512m` | `NFR-01`, `NFR-02` | `docker-compose.yml` (`mem_limit: 512m`, `memswap_limit: 768m`), `scripts/measure.sh` | `UNVERIFIED` | Chỉ kiểm chứng tĩnh cấu hình; cần đo runtime trên Docker ([HUMAN_TODO.md](HUMAN_TODO.md) #5) |
| `AC-20` | CPU TB ≤ 60% (`cpus: 0.6`); `nice 19`/`ionice -c3`; chỉ `ffmpeg -c copy` | `NFR-03`, `FR-26` | `scripts/audit.sh` (`libx264`/`libx265` grep = 0), `scripts/entrypoint.sh`, `docker-compose.yml` | `PASS` (tĩnh) / `UNVERIFIED` (`docker stats`/`ps`) | Cần đo runtime trên Docker ([HUMAN_TODO.md](HUMAN_TODO.md) #5) |
| `AC-21` | `tmp/` rỗng sau mỗi job; kiểm soát ổ cứng `LOW_DISK` & `DISK_HARD_STOP_MB` | `NFR-04`, `FR-27`, `FR-35`, `EC-06` | `tests/integration/test_disk_limits.py`, `tests/integration/test_e2e.py`, `tests/integration/test_worker_pipeline.py` | `PASS` | Đã kiểm chứng cả `INSUFFICIENT_DISK` + `LOW_DISK` + `409` resume |
| `AC-22` | Concurrency = 1 (`count_active() <= 1` tại mọi thời điểm), `--workers 1` | `FR-08`, `FR-09`, `NFR-06` | `tests/integration/test_worker_manager.py`, `tests/integration/test_e2e.py`, `scripts/audit.sh` | `PASS` | — |
| `AC-23` | Đủ 18 mã lỗi + 5 lý do tạm dừng thân thiện từ `app/ui_copy.py`; giải thích + "Nên làm" + nút đúng; mã thô trong mục gấp | `NFR-24` | `tests/unit/test_ui_copy.py`, `tests/integration/test_pages.py` | `PASS` | — |
| `AC-24` | Không emoji, gradient, `backdrop-blur`, `uppercase`, `animate-*`, màu Tailwind mặc định, `\|safe`, thuật ngữ thô | `NFR-16`, `NFR-23`, `NFR-24` | `tests/unit/test_ui_rules.py`, `app/static/app.js` (279 dòng ≤ 300), `scripts/audit.sh` | `PASS` | Đã kiểm tra tự động AST/regex |
| `AC-25` | Bàn phím (Tab/Enter/Esc), khóa tiêu điểm modal/drawer, responsive `390px`, tương phản ≥ 4,5:1 | `NFR-24` | Cấu trúc ARIA/focus-trap/token màu kiểm tra tĩnh trong `base.html`/`index.html`/`app.js` | `PASS` (tĩnh) / `UNVERIFIED` (bằng mắt) | Cần duyệt trực quan trình duyệt ở `1280px` & `390px` ([HUMAN_TODO.md](HUMAN_TODO.md) #6) |

## 4. Truy vết `FR` / `NFR` trọng yếu bổ sung

- **Lựa chọn format & guard kích thước (`FR-23`..`FR-28`, `EC-02`, `EC-18`):** `tests/unit/test_format_selection.py` (6 tests), `tests/unit/test_downloader.py`, `tests/unit/test_media_parse.py` (probe/thumbnail/caption), `tests/unit/test_caption.py` (≤ 1024 ký tự, không `parse_mode`).
- **Circuit breaker & retry backoff (`FR-32`..`FR-36`, `EC-01`, `EC-05`):** `tests/unit/test_errors.py` (37 tests đủ 18 mã lỗi), `tests/integration/test_worker_manager.py`.
- **SQLite WAL, transaction & backup (`NFR-08`, `NFR-18`, `NFR-20`):** `tests/unit/test_db.py`, `tests/unit/test_repo.py`, `tests/unit/test_cli.py`, `scripts/backup_db.sh`.
- **Không đọc video vào RAM (`NFR-05`):** Xác nhận bằng `scripts/audit.sh` [5/7] (`app/worker/uploader.py` chỉ truyền `str(video_path)` cho Telethon `send_file`, `part_size_kb=512`).
- **Tài liệu & cấu hình (`NFR-10`..`NFR-14`, `NFR-19`, `NFR-22`):** `tests/unit/test_config.py`, `tests/integration/test_security.py`, `Dockerfile`, `docker-compose.yml`, `deploy/*.example`, [DECISIONS.md](DECISIONS.md), [SPEC_ISSUES.md](SPEC_ISSUES.md).

## 5. Hướng dẫn kiểm thử thực tế cho người vận hành

Thực hiện sau khi hoàn tất [HUMAN_TODO.md](HUMAN_TODO.md) #1–#5 trên VPS Linux hoặc Docker Desktop:

0. **Giao diện bằng mắt (`1280px` và `390px`, `UI_DESIGN_RULES.md` §10):**
   - Kiểm tra không cuộn ngang ở `390px`; dùng Tab/Enter/Esc cho thanh thêm link, chip lọc, modal chi tiết video, drawer cài đặt.
   - Kiểm tra DevTools Console không có lỗi JS và chỉ mở đúng 1 kết nối `EventSource` (`/api/events`).
   - Thử tạo/xem các trạng thái lỗi và tạm dừng để đọc câu chữ tiếng Việt thân thiện + mục gấp "Thông tin kỹ thuật".
a. **1 video ngắn (< 5 phút):** thêm URL → kiểm tra chuyển `done`, xem trực tiếp trên Telegram Channel (ảnh thu nhỏ, thời lượng, hashtag `#yt_<ID>`), `ls ./tmp` rỗng.
b. **3 video hỗn hợp:** 1 video dài > 60 phút + 1 Shorts + 1 video bị khóa/riêng tư/giới hạn tuổi → kiểm tra hạ bậc độ phân giải (`MAX_FILE_SIZE_MB`) và phân loại đúng `error_code`.
c. **20 video qua đêm + đo tài nguyên:** chạy `./scripts/measure.sh` khi đang tải/upload để xác nhận RSS ≤ 300MB (đỉnh ≤ 450MB), CPU TB ≤ 60% 1 core, `OOMKilled=false`, sáng kiểm tra `tmp/` rỗng và thống kê khớp.
d. **Kill đột ngột (`AC-18`):** chạy `docker kill -s KILL <container>` khi job đang ở trạng thái `uploading` → `docker compose up -d` → job tự quay về `pending` (không tăng `attempts`), `tmp/` được dọn sạch, worker tiếp tục và hoàn tất job.
