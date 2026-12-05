# EXECUTION_PROMPTS — Chuỗi prompt thực thi theo phase

Cách dùng: copy **nguyên khối** trong mỗi ô ```` ```text ```` dán vào AI Coding Agent (Claude Code / Cursor / Windsurf / Codex). Chạy **tuần tự Phase 1 → 7**; chỉ sang phase sau khi mọi mục **Definition of Done (DoD)** của phase trước đã đạt. Mỗi prompt đã tự chứa bối cảnh nên có thể dán vào phiên chat mới.

## Bước 0 — Chuẩn bị (làm thủ công, 5 phút)

```bash
mkdir yt-to-tg-archiver && cd yt-to-tg-archiver
git init
mkdir docs
# Giải nén bộ tài liệu, sao chép 9 file spec vào docs/ và AGENTS.md ra root
cp /đường/dẫn/yt-to-tg-archiver-docs/{CONTEXT,BUSINESS_ANALYSIS,SRS,TECH_STACK,SYSTEM_DESIGN,DATABASE_AND_API,UI_DESIGN_RULES,DEPLOYMENT_AND_OPS,EXECUTION_PROMPTS}.md docs/
cp /đường/dẫn/yt-to-tg-archiver-docs/AGENTS.md ./AGENTS.md
cp AGENTS.md CLAUDE.md          # nếu dùng Claude Code
git add -A && git commit -m "docs: add spec"
```
Máy dev cần: Python 3.12, `ffmpeg`/`ffprobe` trong PATH (chỉ cần cho test thủ công), Docker (từ Phase 6).

---

## Khối ngữ cảnh chung (đã nhúng sẵn trong từng prompt bên dưới)

```text
BỐI CẢNH: Dự án "YT-to-TG Archiver" (repo yt-to-tg-archiver): web app FastAPI chạy 1 process, tự tải video YouTube
(yt-dlp) về VPS rồi upload lên Telegram Channel (Telethon, Bot Token), xóa file tạm, sang video kế tiếp.
RÀNG BUỘC CỨNG: VPS 1 vCPU, ~1GB RAM trống (container mem_limit 512m, cpus 0.6), ổ cứng nhỏ → concurrency=1,
SQLite, KHÔNG Redis/Celery/Node, KHÔNG re-encode (ffmpeg chỉ -c copy), KHÔNG nạp file video vào RAM, dọn tmp trong finally.
TÀI LIỆU: Đọc AGENTS.md (root) và các file docs/ nêu trong phase. Mâu thuẫn → ưu tiên:
DATABASE_AND_API > SRS > SYSTEM_DESIGN > DEPLOYMENT_AND_OPS > TECH_STACK. Spec đã rõ thì làm, đừng hỏi lại.
HỢP ĐỒNG: job status = pending|downloading|uploading|done|failed; bảng = jobs, sources, job_logs, app_state;
worker state = idle|busy|cooldown|pausing|paused; pause_reason = USER|LOW_DISK|YOUTUBE_BLOCKED|COOKIES_EXPIRED|TELEGRAM_AUTH;
mã lỗi theo docs/SRS.md §4; biến môi trường theo docs/DEPLOYMENT_AND_OPS.md §3; endpoint/payload/SSE theo docs/DATABASE_AND_API.md.
```

---

## PHASE 1 — Khởi tạo dự án, cấu hình & Database

```text
BỐI CẢNH: Dự án "YT-to-TG Archiver" (repo yt-to-tg-archiver): web app FastAPI chạy 1 process, tự tải video YouTube
(yt-dlp) về VPS rồi upload lên Telegram Channel (Telethon, Bot Token), xóa file tạm, sang video kế tiếp.
RÀNG BUỘC CỨNG: VPS 1 vCPU, ~1GB RAM trống (container mem_limit 512m, cpus 0.6), ổ cứng nhỏ → concurrency=1,
SQLite, KHÔNG Redis/Celery/Node, KHÔNG re-encode (ffmpeg chỉ -c copy), KHÔNG nạp file video vào RAM, dọn tmp trong finally.
TÀI LIỆU: Đọc AGENTS.md và docs/CONTEXT.md, docs/SRS.md (§2.1, §2.2, §4), docs/DATABASE_AND_API.md (§1–§2, §4),
docs/SYSTEM_DESIGN.md (§1–§3, §10), docs/TECH_STACK.md (§3), docs/DEPLOYMENT_AND_OPS.md (§3).
Mâu thuẫn → DATABASE_AND_API > SRS > SYSTEM_DESIGN > DEPLOYMENT_AND_OPS > TECH_STACK.

NHIỆM VỤ — PHASE 1: Khởi tạo khung dự án, cấu hình, schema SQLite, tầng repo, tiện ích thuần (URL, lỗi, EventBus).

LÀM CÁC VIỆC SAU (đúng đường dẫn trong AGENTS.md §4):
1. Tạo cây thư mục + các file rỗng/stub còn thiếu cho các phase sau (chỉ __init__.py và docstring 1 dòng).
2. requirements.txt, requirements-dev.txt, pyproject.toml (ruff + pytest asyncio_mode=auto), Makefile (đủ target ở AGENTS.md §7),
   .env.example (nguyên văn DEPLOYMENT_AND_OPS.md §3.2), .gitignore, .dockerignore, data/.gitkeep, tmp/.gitkeep.
3. app/config.py: class Settings (pydantic-settings) cho TOÀN BỘ biến ở DEPLOYMENT_AND_OPS.md §3.1, có kiểu & mặc định đúng bảng;
   property tiện ích (vd. tg_channel_abs_id, ladder -> list[int], max_file_size_bytes); validator: MAX_FILE_SIZE_MB <= 1950,
   RESOLUTION_LADDER giảm dần & > 0, JOB_COOLDOWN_MIN<=MAX, YTDLP_SLEEP_MIN<=MAX; thiếu SESSION_SECRET/ADMIN_PASSWORD_HASH → lỗi rõ ràng
   (nhưng cho phép bỏ qua khi UPLOAD_BACKEND=dummy và biến môi trường APP_ENV=test). get_settings() có lru_cache.
4. app/db.py: connect() aiosqlite với đủ PRAGMA (DATABASE_AND_API.md §1), init_db() chạy migration v1 (schema §2, dùng PRAGMA user_version),
   utcnow_iso() (định dạng YYYY-MM-DDTHH:MM:SS.mmmZ), context manager transaction().
5. app/errors.py: class AppError(code, message, http_status=400, retryable=False); bảng ERROR_CATALOG cho mọi error_code ở SRS.md §4
   (retryable, auto_pause); hàm thuần classify_ytdlp_error(message: str) -> AppError theo bảng nhận diện (không phân biệt hoa thường,
   chấp nhận dấu nháy ' và ’); exception handler FastAPI trả {"error":{"code","message"}}.
6. app/urls.py: hàm thuần classify_line(line) -> ParsedLine(kind in video|playlist|channel|invalid, video_id|None, canonical_url|None, tabs?),
   parse_input(text, max_lines) -> (items, invalid_lines). Theo FR-03, NFR-15 (chỉ host youtube.com, www., m., music., youtu.be);
   hỗ trợ watch?v=, youtu.be, /shorts/, /live/, /embed/, ID trần 11 ký tự; watch?v=X&list=Y -> video X; playlist?list=; /@handle, /channel/UC..., /c/..., /user/...;
   chuẩn hóa channel về URL gốc (không kèm tab). Mất trùng trong cùng input (giữ thứ tự xuất hiện đầu tiên).
7. app/repo.py: TOÀN BỘ SQL tham số hóa. Hàm tối thiểu (async): enqueue_videos(items, source_id, priority) -> (added, duplicates, existing[]),
   create_source, update_source, get_source, claim_next_job(now) (chỉ claim khi count_active()==0), count_active, set_phase(job_id, phase_detail, wait_until=None),
   update_progress(job_id, percent, speed_bps, eta_sec), update_job_metadata(job_id, **fields), mark_uploading(job_id, file_size_bytes),
   mark_done(job_id, chat_id, message_id, link), mark_retry_or_failed(job_id, error: AppError, now) (áp dụng backoff của FR-33,
   attempts>=max_attempts hoặc non-retryable -> failed), mark_failed(job_id, error), requeue_active_after_interrupt(job_id),
   retry_job, retry_all_failed, delete_job (JOB_ACTIVE nếu active), delete_bulk(status), list_jobs(status,q,source_id,limit,offset,sort) -> (items,total),
   get_job, get_stats, add_log (cắt message 2000, giữ ≤200 dòng/job), get_logs(job_id, limit), prune_logs(days), get_state/set_state, is_paused/set_paused(reason),
   recover_jobs() (FR-30, SYSTEM_DESIGN §3 & §10.1). Chuyển trạng thái chỉ qua repo và kiểm tra bảng chuyển hợp lệ (SYSTEM_DESIGN §3), sai -> AppError INVALID_TRANSITION.
8. app/schemas.py: pydantic models cho request/response ở DATABASE_AND_API.md §5 (JobOut, EnqueueRequest, EnqueueResponse, StatsOut, WorkerOut, SystemOut...).
9. app/events.py: class EventBus (subscribe/unsubscribe/publish, queue 200, giới hạn SSE_MAX_CLIENTS, bỏ progress cũ khi đầy, id tăng dần),
   hàm format_sse(event, data, id) và ProgressReporter (throttle theo SSE_PROGRESS_INTERVAL_SEC, speed trung bình trượt 5 giây).
10. app/main.py: app factory + lifespan tối thiểu: load settings, init_db, wipe tmp, recover_jobs (log số job phục hồi), GET /healthz. Chưa khởi động worker.
11. Test (tests/unit): test_urls.py (≥25 ca gồm URL rác, shorts, youtu.be?t=, list=, handle, channel id, host lạ), test_errors.py (mỗi mã lỗi ≥1 ca),
    test_repo.py (dùng SQLite tạm: dedup, claim nguyên tử, backoff, recover_jobs không tăng attempts, transition hợp lệ/không hợp lệ,
    list_jobs lọc/tìm kiếm/phân trang/sort, delete active -> JOB_ACTIVE), test_config.py (validator), test_events.py.

RÀNG BUỘC: Không SQL ngoài repo.py; không f-string SQL; không print; type hints đầy đủ; không thêm dependency ngoài TECH_STACK.md §3.

DEFINITION OF DONE (tự kiểm tra và báo cáo từng mục):
[ ] make lint sạch; make test xanh.
[ ] `python -c "from app.config import get_settings"` hoạt động với .env.example (APP_ENV=test).
[ ] init_db() tạo đủ 4 bảng, 6 index, 1 trigger; PRAGMA user_version = 1; chạy lại không lỗi (idempotent).
[ ] enqueue cùng video_id 2 lần -> 1 bản ghi, duplicates đúng, existing[] có job_id & status.
[ ] claim_next_job không trả job khi next_attempt_at > now và không claim khi đã có job active.
[ ] mark_retry_or_failed: lần 1 delay=60s, lần 2=120s, lần 3 -> failed; lỗi non-retryable -> failed ngay.
[ ] recover_jobs đưa downloading/uploading -> pending, attempts giảm 1 (tối thiểu 0), ghi job_logs.
[ ] uvicorn chạy được và GET /healthz trả {"status":"ok"}.
[ ] grep không thấy f-string SQL; mọi SQL chỉ nằm trong app/repo.py (và migration trong db.py).
Báo cáo cuối: danh sách file, kết quả lệnh, các mục DoD, vấn đề cần quyết định.
```

---

## PHASE 2 — Core Worker: yt-dlp, ffmpeg, pipeline, WorkerManager

```text
BỐI CẢNH: Dự án "YT-to-TG Archiver" (repo yt-to-tg-archiver): web app FastAPI chạy 1 process, tự tải video YouTube
(yt-dlp) về VPS rồi upload lên Telegram Channel (Telethon, Bot Token), xóa file tạm, sang video kế tiếp.
RÀNG BUỘC CỨNG: VPS 1 vCPU, ~1GB RAM trống (container mem_limit 512m, cpus 0.6), ổ cứng nhỏ → concurrency=1,
SQLite, KHÔNG Redis/Celery/Node, KHÔNG re-encode (ffmpeg chỉ -c copy), KHÔNG nạp file video vào RAM, dọn tmp trong finally.
TÀI LIỆU: Đọc AGENTS.md, docs/SRS.md (§2.2, §2.5, §2.6, §4, §6), docs/SYSTEM_DESIGN.md (§3–§6, §8, §10),
docs/TECH_STACK.md (§4, §5), docs/DATABASE_AND_API.md (§2, §6).
Mâu thuẫn → DATABASE_AND_API > SRS > SYSTEM_DESIGN > DEPLOYMENT_AND_OPS > TECH_STACK.
TRẠNG THÁI HIỆN TẠI: Phase 1 đã xong (config, db, repo, errors, urls, events, schemas, main tối thiểu).

NHIỆM VỤ — PHASE 2: Hiện thực lõi worker chạy end-to-end (download → probe → "upload" bằng DummyUploader → cleanup) mà CHƯA cần Telegram.

LÀM CÁC VIỆC SAU:
1. app/worker/cleanup.py: wipe_tmp(), job_dir(job_id), remove_job_dir(job_id) (rmtree ignore_errors, an toàn khi bị cancel),
   sweep_orphans(active_job_id), disk_free_bytes(path), tmp_used_bytes(), has_enough_disk(need_bytes).
2. app/worker/downloader.py:
   - fetch_info(url, settings, cookie_path) -> dict: yt_dlp.YoutubeDL extract_info(download=False) theo TECH_STACK §4.3, chạy trong executor max_workers=1.
   - Hàm THUẦN choose_format(info, ladder, max_bytes, free_bytes, safety_bytes) -> FormatPlan theo SYSTEM_DESIGN §6 (bậc thang, avc1+m4a, progressive, dự phòng non-H.264→mkv is_streamable=False,
     est*2.1+safety <= free, ném AppError FILE_TOO_LARGE / INSUFFICIENT_DISK / NO_COMPATIBLE_FORMAT).
   - validate_info(info): từ chối is_live/is_upcoming (LIVE_NOT_ARCHIVABLE); ánh xạ availability private/needs_auth...
   - download(plan, job_dir, settings, cookie_copy, hooks, cancel_event) -> Path theo TECH_STACK §4.2 (postprocessor_args merger+ffmpeg_o "-c copy -movflags +faststart",
     max_filesize, sleep_interval ngẫu nhiên, js_runtimes theo JS_RUNTIME). Progress hook: gộp % của 2 stream theo estimated tổng, phát qua callback;
     hủy nếu cancel_event, nếu tổng bytes > MAX_FILE_SIZE, hoặc free disk < DISK_HARD_STOP_MB (kiểm tra mỗi ≥5s). Tìm file kết quả bằng glob, bỏ .part/.ytdl/.jpg (EC-18).
   - Mọi ngoại lệ yt-dlp (DownloadError…) -> classify_ytdlp_error().
   - Copy cookies.txt vào job_dir/cookies.txt trước khi tải; sau job thành công, nếu bản sao còn hợp lệ (có cookie youtube) thì ghi đè ngược (atomic, 0600).
3. app/worker/media.py: probe(path) qua ffprobe JSON (timeout 60s) -> MediaMeta(duration,width,height,codec,size);
   make_thumbnail(path, duration, dir) theo TECH_STACK §5 (nice 19, ≤320px, ≤200KB, tăng -q:v tối đa 2 lần); build_caption(job_meta) theo SRS §5 (≤1024 ký tự, cắt tiêu đề bằng "…").
   Mọi subprocess: create_subprocess_exec, stdin=DEVNULL, timeout, KHÔNG shell=True.
4. app/worker/dummy_uploader.py và Protocol Uploader trong app/worker/uploader.py (chỉ định nghĩa Protocol + factory get_uploader(settings) trả DummyUploader khi UPLOAD_BACKEND=dummy;
   nhánh telegram để NotImplementedError — Phase 3 làm). DummyUploader mô phỏng progress & trả (chat_id=-1001, message_id tăng dần, link giả).
5. app/worker/extractor.py: resolve_source(source_id, url, kind, tabs) chạy extract_flat='in_playlist' (TECH_STACK §4.4) trong executor riêng max_workers=1;
   chuẩn hóa URL tab channel (/videos,/shorts,/streams, bỏ qua tab không tồn tại bằng log warn); chèn theo lô 200/transaction qua repo.enqueue_videos; cập nhật sources
   (total_found/added/duplicates/status ready|failed) và phát SSE source_update qua EventBus; lọc id đúng regex 11 ký tự.
6. app/worker/pipeline.py: process_job(job) theo SYSTEM_DESIGN §4: fetch_info → validate → choose_format (free disk thực) → ghi metadata/selected_format vào DB →
   download (SSE progress) → probe → thumbnail → repo.mark_uploading → uploader.upload → repo.mark_done → finally remove_job_dir (shield).
   Ghi job_logs ở mỗi bước. Lỗi → AppError → repo.mark_retry_or_failed hoặc mark_failed; CancelledError phân biệt cancel_reason 'user' (→ failed CANCELLED) và 'shutdown' (→ requeue_active_after_interrupt).
   Publish SSE job_update / stats / worker khi đổi trạng thái (EventBus).
7. app/worker/manager.py: WorkerManager theo SYSTEM_DESIGN §5: start() (recover + loop), _run(), wake(), pause()/resume() (graceful, trạng thái bền trong app_state, state 'pausing'),
   cancel_current(job_id), stop() (timeout 45s), auto_pause(reason), kiểm tra LOW_DISK trước khi claim, circuit breaker YT_BLOCK_THRESHOLD (reset khi job thành công),
   auto-pause theo bảng SRS §4 (COOKIES_EXPIRED, TELEGRAM_AUTH), cooldown ngẫu nhiên ngủ từng bước 1s, snapshot() trả đúng cấu trúc GET /api/worker.
8. app/system.py: disk/RSS (đọc /proc/self/status VmRSS)/load/uptime; check_js_runtime(), check_ffmpeg(), check_cryptg().
9. Gắn vào lifespan (main.py): tạo EventBus, WorkerManager (start sau recovery, stop khi shutdown). Tạo app.state.manager, app.state.bus.
10. Test:
    - tests/unit/test_format_selection.py: fixtures JSON info mẫu (video có avc1 720p; 2h video vượt trần→hạ 480; chỉ vp9/av1→fallback mkv; thiếu ổ cứng; không có size→bảo thủ; progressive-only).
    - tests/unit/test_caption.py, test_media_parse.py (parse ffprobe JSON mẫu).
    - tests/integration/test_worker_pipeline.py: monkeypatch fetch_info/download tạo file giả; DummyUploader; kiểm tra pending→done, tmp sạch, logs, SSE events;
      kịch bản lỗi retryable (backoff, next_attempt_at), non-retryable, cancel, shutdown (requeue), breaker -> pause YOUTUBE_BLOCKED, LOW_DISK -> pause.
    - Test khẳng định concurrency=1: chạy 5 job, theo dõi max(count_active()) <= 1.
    - Test mạng thật đánh dấu @pytest.mark.network, MẶC ĐỊNH bị bỏ qua (cấu hình pyproject: -m "not network").

RÀNG BUỘC: KHÔNG re-encode; KHÔNG đọc cả file vào RAM; KHÔNG chạy >1 job; mọi sleep dùng asyncio.sleep; KHÔNG gọi mạng thật trong test mặc định.

DEFINITION OF DONE:
[ ] make lint sạch; make test xanh (không cần mạng).
[ ] choose_format đạt toàn bộ kịch bản fixture; không bao giờ trả plan có est > MAX hoặc est*2.1+safety > free.
[ ] Pipeline với DummyUploader đưa job pending → done, tmp/ rỗng sau job (cả khi lỗi, khi cancel).
[ ] Backoff đúng (60s, 120s…), breaker pause YOUTUBE_BLOCKED sau 3 lỗi chặn liên tiếp, LOW_DISK auto-pause.
[ ] Pause graceful: job đang chạy hoàn tất, state 'pausing' → 'paused'; trạng thái paused bền qua restart.
[ ] grep -R "libx264\|shell=True" app/ trả rỗng; ffmpeg chỉ xuất hiện với -c copy hoặc lệnh thumbnail.
[ ] (Thủ công, tùy chọn) với mạng thật + UPLOAD_BACKEND=dummy: 1 video ngắn tải xong, file .mp4 faststart, tmp dọn sạch. Ghi lại RSS đỉnh.
Báo cáo cuối: như AGENTS.md §8.
```

---

## PHASE 3 — Telegram MTProto Uploader (Telethon)

```text
BỐI CẢNH: Dự án "YT-to-TG Archiver" (repo yt-to-tg-archiver): web app FastAPI chạy 1 process, tự tải video YouTube
(yt-dlp) về VPS rồi upload lên Telegram Channel (Telethon, Bot Token), xóa file tạm, sang video kế tiếp.
RÀNG BUỘC CỨNG: VPS 1 vCPU, ~1GB RAM trống (container mem_limit 512m, cpus 0.6), ổ cứng nhỏ → concurrency=1,
SQLite, KHÔNG Redis/Celery/Node, KHÔNG re-encode, KHÔNG nạp file video vào RAM (truyền ĐƯỜNG DẪN cho Telethon), dọn tmp trong finally.
TÀI LIỆU: Đọc AGENTS.md, docs/SRS.md (§2.5 FR-29, §2.6 FR-31/32/35, §4, §5), docs/TECH_STACK.md (§6),
docs/DEPLOYMENT_AND_OPS.md (§4), docs/SYSTEM_DESIGN.md (§4, §10.1).
TRẠNG THÁI HIỆN TẠI: Phase 1–2 đã xong; pipeline chạy với DummyUploader; Protocol Uploader đã có trong app/worker/uploader.py.

NHIỆM VỤ — PHASE 3: Hiện thực TelegramUploader thật bằng Telethon, tích hợp vào pipeline, kèm CLI kiểm tra.

LÀM CÁC VIỆC SAU:
1. app/worker/uploader.py: class TelegramUploader theo TECH_STACK §6:
   - connect(): TelegramClient(session=DATA_DIR/TG_SESSION_NAME, flood_sleep_threshold=0, receive_updates=False, request_retries=3, connection_retries=5, retry_delay=2, auto_reconnect=True, timeout=20),
     start(bot_token=...), resolve entity bằng PeerChannel(abs_id); ném AppError('TELEGRAM_AUTH') cho các lỗi xác thực/quyền (liệt kê trong TECH_STACK §6).
   - disconnect(); is_connected(); verify_target() kiểm tra bot là admin có quyền đăng bài (get_permissions) nếu API cho phép.
   - upload(job, video_path, thumb_path, meta, caption, progress_cb, cancel_check) -> UploadResult(chat_id, message_id, link):
     send_file(file=str(path), caption, thumb, supports_streaming=True, force_document=not job.is_streamable, part_size_kb=512,
     attributes=[DocumentAttributeVideo(duration, w, h, supports_streaming=True)] khi streamable, progress_callback ĐỒNG BỘ gọi ProgressReporter (throttle 1/s, % và speed).
   - FloodWaitError/SlowModeWaitError: repo.set_phase('flood_wait', wait_until), publish SSE job_update + worker, ngủ (seconds+2) bằng vòng asyncio.sleep(1) để cancel/pause-aware, rồi thử lại
     tối đa TG_MAX_FLOOD_RETRIES; vượt → AppError('UPLOAD_FAILED', retryable). Xóa phase_detail sau khi thử lại.
   - Lỗi mạng (ConnectionError/TimeoutError/OSError/RPCError khác): retry nội bộ 3 lần với 5s/15s/45s rồi AppError('UPLOAD_FAILED', retryable).
   - Lỗi kích thước (FilePartsInvalid/FilePartTooBig...) → AppError('FILE_TOO_LARGE').
   - build_message_link(chat_id, message_id, username) theo TECH_STACK §6 (private: t.me/c/<abs>/<id>; public: t.me/<username>/<id>).
   - Nếu import cryptg thất bại → log WARNING 1 lần (system.check_cryptg()).
2. get_uploader(settings) trả TelegramUploader khi UPLOAD_BACKEND=telegram; tạo/connect trong lifespan (main.py). Kết nối thất bại vì xác thực → app vẫn khởi động,
   đặt worker paused với pause_reason=TELEGRAM_AUTH (FR-35), log rõ nguyên nhân.
3. Tích hợp pipeline: sau probe/thumbnail gọi uploader.upload; lỗi TELEGRAM_AUTH → manager.auto_pause('TELEGRAM_AUTH') và job về pending (không tính attempt thất bại vĩnh viễn: dùng requeue_active_after_interrupt).
   Lưu telegram_chat_id/message_id/link và file_size_bytes vào DB khi done.
4. app/cli.py: lệnh `verify-telegram` (kết nối bằng cùng cấu hình, in tên bot, tên/ID channel, kết quả kiểm tra quyền; thử gửi tin nhắn "archiver check" rồi xóa nếu có quyền xóa, nếu không thì chỉ báo message id;
   mã thoát 0/1) và lệnh `check-env` (in giá trị cấu hình đã che secret, kiểm tra ffmpeg/ffprobe/JS runtime/cryptg).
5. Test (tests/unit + integration) với FakeTelegramClient (KHÔNG mạng): upload thành công (đúng tham số send_file: path là str, supports_streaming=True, attributes, thumb),
   FloodWait 2 lần rồi OK (kiểm tra thời gian ngủ giả lập bằng monkeypatch asyncio.sleep, set_phase flood_wait), FloodWait vượt ngưỡng → UPLOAD_FAILED, lỗi mạng retry 3 lần,
   ChatWriteForbidden → TELEGRAM_AUTH, build_message_link private/public, callback progress throttle, file không bị đọc vào RAM (assert tham số là đường dẫn, không phải bytes).

RÀNG BUỘC: Chỉ Bot Token (không số điện thoại); không log token/hash; không đọc file vào RAM; không để FloodWait chặn event loop; không gọi mạng thật trong test tự động.

DEFINITION OF DONE:
[ ] make lint sạch; make test xanh.
[ ] Với UPLOAD_BACKEND=dummy mọi test Phase 2 vẫn xanh.
[ ] FakeClient nhận đúng đối số: file là chuỗi đường dẫn; supports_streaming=True; attributes có DocumentAttributeVideo(duration,w,h); thumb là đường dẫn; part_size_kb=512.
[ ] FloodWait: UI nhận job_update có phase_detail='flood_wait' + wait_until; sau khi hết chờ job tiếp tục; không vượt TG_MAX_FLOOD_RETRIES.
[ ] TELEGRAM_AUTH → worker paused, job không bị failed vĩnh viễn.
[ ] `python -m app.cli verify-telegram` và `check-env` chạy được (không crash khi thiếu cấu hình, in thông báo rõ).
[ ] (Thủ công, cần token thật) verify-telegram OK; upload 1 file mp4 nhỏ thật → tin nhắn dạng video xem được, caption đúng định dạng SRS §5 có #yt_<ID>.
Báo cáo cuối: như AGENTS.md §8, kèm ghi chú nếu API Telethon thực tế khác tài liệu.
```

---

## PHASE 4 — FastAPI REST API, SSE & xác thực cơ bản

```text
BỐI CẢNH: Dự án "YT-to-TG Archiver" (repo yt-to-tg-archiver): web app FastAPI chạy 1 process, tự tải video YouTube
(yt-dlp) về VPS rồi upload lên Telegram Channel (Telethon, Bot Token), xóa file tạm, sang video kế tiếp.
RÀNG BUỘC CỨNG: VPS 1 vCPU, ~1GB RAM trống (container mem_limit 512m, cpus 0.6), ổ cứng nhỏ → concurrency=1,
SQLite, KHÔNG Redis/Celery/Node, KHÔNG re-encode, KHÔNG nạp file video vào RAM, dọn tmp trong finally.
TÀI LIỆU: Đọc AGENTS.md, docs/DATABASE_AND_API.md (TOÀN BỘ §3–§6), docs/SRS.md (§2.1–§2.4, NFR-10..16),
docs/SYSTEM_DESIGN.md (§5, §7), docs/BUSINESS_ANALYSIS.md (§5 AC-01..AC-17).
TRẠNG THÁI HIỆN TẠI: Phase 1–3 đã xong (repo, worker, uploader, EventBus, manager trong app.state).

NHIỆM VỤ — PHASE 4: Hiện thực toàn bộ REST API JSON, SSE và xác thực session cơ bản. (UI HTMX là Phase 5; chặn rate-limit/CSRF nâng cao là Phase 6.)

LÀM CÁC VIỆC SAU:
1. app/auth.py: hash_password()/verify_password() bằng hashlib.scrypt (N=16384,r=8,p=1) định dạng `scrypt:<N>:<r>:<p>:<salt_b64url>:<hash_b64url>`, so sánh hmac.compare_digest;
   SessionMiddleware (itsdangerous) cookie HttpOnly, SameSite=Strict, Secure theo COOKIE_SECURE, max_age = SESSION_MAX_AGE_HOURS; dependency require_auth
   (API: 401 UNAUTHORIZED JSON; trang HTML: 303 → /login). CLI `python -m app.cli hash-password` (nhập bằng getpass, không echo, in chuỗi hash).
2. app/routers/auth.py: GET /login (trang Jinja tối giản login.html), POST /login (form username, password → 303 /), POST /logout.
3. app/routers/jobs.py (tất cả có require_auth): POST /api/jobs/enqueue (202; dùng urls.parse_input; video → repo.enqueue_videos ngay, source kind 'video_list';
   channel/playlist → tạo sources 'resolving' + asyncio.create_task(extractor.resolve_source) có giữ tham chiếu; wake worker; NO_VALID_URL 422; body >1MB → 413),
   GET /api/jobs, GET /api/jobs/{id} (kèm 50 logs), POST /api/jobs/{id}/retry, POST /api/jobs/retry-failed, POST /api/jobs/{id}/cancel (manager.cancel_current),
   DELETE /api/jobs/{id}, DELETE /api/jobs?status=, GET /api/sources/{id}, GET /api/stats. Payload/mã lỗi đúng DATABASE_AND_API.md §5.
4. app/routers/worker.py: GET /api/worker, POST /api/worker/pause, POST /api/worker/resume (409 LOW_DISK nếu free < MIN_FREE_DISK_MB).
5. app/routers/system.py: GET /healthz (không auth), GET /api/system (đúng §5.7).
6. app/routers/settings.py: GET/PUT/DELETE /api/settings/cookies: PUT multipart (≤1MB), validate Netscape đúng quy tắc §5.8, ghi atomic (tmp + os.replace), chmod 0600,
   cập nhật app_state.cookies_updated_at; GET trả trạng thái (số cookie youtube, hết hạn sớm nhất, expired) KHÔNG trả nội dung; nếu pause_reason='COOKIES_EXPIRED' thì chỉ
   gỡ pause khi người dùng bấm Resume (không tự gỡ).
7. app/routers/events.py: GET /api/events SSE theo DATABASE_AND_API.md §6 và SYSTEM_DESIGN §7: StreamingResponse, header đúng, retry: 3000, hello snapshot ngay,
   heartbeat ": ping" mỗi 15s, giới hạn SSE_MAX_CLIENTS (503 SSE_LIMIT), unsubscribe khi ngắt, task SystemSampler publish `system` mỗi 5s (khởi động/hủy trong lifespan),
   phát `stats` (debounce 500ms) và `worker` khi thay đổi.
8. Gắn routers vào main.py; exception handler AppError & RequestValidationError → {"error":{"code":"VALIDATION_ERROR",...}} (400/422 theo spec).
9. Test (tests/integration, httpx.AsyncClient + ASGI transport, UPLOAD_BACKEND=dummy, worker tắt hoặc giả): test_api.py bao phủ AC-01..AC-11, AC-16 (401), AC-17 (cookies hợp lệ/không);
   test_sse.py: nhận hello, nhận job_update/progress khi publish, giới hạn client, heartbeat (rút ngắn bằng cấu hình test), ngắt kết nối giải phóng chỗ.
   Unit: test_auth.py (scrypt round-trip, sai mật khẩu, định dạng hash hỏng).

RÀNG BUỘC: Mọi route (trừ /login, /healthz) phải có require_auth; không SQL ngoài repo; không trả secret/cookies; không blocking call trong event loop.

DEFINITION OF DONE:
[ ] make lint sạch; make test xanh.
[ ] Mọi endpoint trong DATABASE_AND_API.md §4 (trừ nhóm /ui/*) tồn tại, đúng method/đường dẫn/mã trạng thái/payload (so sánh từng dòng).
[ ] AC-01..AC-11, AC-16, AC-17 có test tự động tương ứng và xanh.
[ ] curl thủ công: login → POST /api/jobs/enqueue 3 URL → GET /api/jobs thấy 3 job; GET /api/events trả hello rồi tiếp tục stream (curl -N).
[ ] DELETE job active → 409 JOB_ACTIVE; cancel job không active → 409 INVALID_TRANSITION.
[ ] SSE: tối đa 5 client, client thứ 6 nhận 503.
[ ] GET /api/settings/cookies không bao giờ chứa nội dung cookies (test grep).
Báo cáo cuối: như AGENTS.md §8, kèm bảng "endpoint → trạng thái đã test".
```

---

## PHASE 5 — Giao diện quản trị (Jinja + HTMX + Alpine + Tailwind CDN)

```text
BỐI CẢNH: Dự án "YT-to-TG Archiver" (repo yt-to-tg-archiver): web app FastAPI chạy 1 process, tự tải video YouTube
(yt-dlp) về VPS rồi upload lên Telegram Channel (Telethon, Bot Token), xóa file tạm, sang video kế tiếp.
RÀNG BUỘC CỨNG: VPS 1 vCPU, ~1GB RAM trống, ổ cứng nhỏ → KHÔNG build Node, KHÔNG framework JS khác; UI chỉ HTML + Jinja2 + HTMX + Alpine.js + Tailwind CDN
(htmx 2.0.4, alpinejs 3.14.8 từ cdn.jsdelivr.net; tailwind play CDN 3.4.17; phông Be Vietnam Pro từ Google Fonts).
TÀI LIỆU: Đọc AGENTS.md, **docs/UI_DESIGN_RULES.md (ĐỌC HẾT, đây là luật cho mọi màu/chữ/hình dạng/câu chữ)**, docs/DATABASE_AND_API.md (§4.2, §5, §6, §7.4 — chỉ lấy ID phần tử, endpoint, payload),
docs/BUSINESS_ANALYSIS.md (§2–§3, AC-06..AC-17, AC-23..AC-25), docs/SYSTEM_DESIGN.md (§7 phần UI), docs/SRS.md (§4 bảng mã lỗi, NFR-24).
Về GIAO DIỆN, UI_DESIGN_RULES.md thắng wireframe cũ trong DATABASE_AND_API.md §7 (chip lọc thay thẻ thống kê, danh sách hàng thay bảng nhiều cột).
TRẠNG THÁI HIỆN TẠI: Phase 1–4 đã xong: toàn bộ /api/*, /api/events, /login (tối giản) hoạt động.

NHIỆM VỤ — PHASE 5: Xây giao diện dashboard THÂN THIỆN: không giống "giao diện do AI sinh", không giống "bảng điều khiển công nghiệp".

LÀM THEO HAI LƯỢT (UI_DESIGN_RULES.md §9.5):
LƯỢT 1 — Kế hoạch (viết trong phản hồi, ≤15 dòng, TRƯỚC khi code): bảng token màu/chữ/bố cục bạn sẽ dùng; đối chiếu với danh sách cấm §2.1 và §2.2;
lựa chọn nào giống mặc định thường gặp thì sửa và ghi lý do vào docs/DECISIONS.md. (Token màu & phông ĐÃ định nghĩa ở §3 — dùng nguyên văn, không tự đổi.)
LƯỢT 2 — Xây dựng theo các mục sau:
1. app/ui_copy.py: STATUS_LABEL, WORKER_STATE_LABEL, PHASE_LABEL, PAUSE_REASON_COPY, ERROR_COPY (ĐỦ 18 mã lỗi trong app/errors.py), TOAST_COPY, error_copy(code), copy_bundle().
   Chép NGUYÊN VĂN câu chữ ở UI_DESIGN_RULES.md §7.3–§7.6. Đây là nguồn duy nhất cho câu chữ: template và app.js không tự gõ chuỗi hiển thị thứ hai.
2. app/templates/base.html (head theo §3.2: preconnect + Be Vietnam Pro + tailwind config tokens + style nhỏ, lang="vi", skip link, vùng #toasts/#modal/#drawer),
   partials/macros.html (icon() SVG inline bộ §3.5, status_chip(), btn()), login.html (§5.10), index.html (bố cục §4.1: đầu trang → banner → #active-job → Thêm video → danh sách),
   partials/stats.html (chip lọc + dòng tổng kết §5.6), partials/jobs_table.html (DANH SÁCH HÀNG §5.7, giữ tên partial và id #jobs-table), partials/job_detail.html (modal §5.9).
3. app/routers/pages.py (require_auth): GET / (render snapshot ban đầu, nhúng copy_bundle() bằng <script type="application/json" id="ui-copy"> qua tojson, KHÔNG |safe),
   GET /ui/stats, GET /ui/jobs (tham số y hệt GET /api/jobs), GET /ui/jobs/{id}. Autoescape bật. Filter Jinja: filesize, duration_vi, status_label, error_copy.
   Giờ giấc render bằng <time datetime="..."> và để app.js định dạng theo múi giờ trình duyệt.
4. app/static/app.js (≤300 dòng, Alpine.data, KHÔNG thư viện thêm):
   - Một EventSource tới /api/events; xử lý hello/progress/job_update/stats/worker/system/source_update/log; tự reconnect; mất kết nối → dòng nhỏ §5.11.
   - progress → cập nhật thanh %, tốc độ, ETA ở #active-job KHÔNG swap HTML (aria-valuenow, cập nhật vùng đọc màn hình tối đa 5 giây/lần);
     job_update/stats/source_update → htmx.trigger('#jobs-table','refresh') và ('#stats','refresh') có debounce 500ms; giữ vị trí cuộn.
   - Hai bước "Tải về / Gửi lên Telegram" trong #active-job (đã xong/hiện tại/chưa tới); flood_wait có đếm ngược từ wait_until; trạng thái rảnh hiển thị "Video kế tiếp" (§5.3).
   - Banner §5.2 từ pause_reason (+ banner ổ cứng thấp khi disk_free < MIN_FREE_DISK_MB — giá trị server nhúng trong JSON); không hiện hai banner cùng lúc.
   - Form thêm video §5.5 (textarea, 3 checkbox tab kênh → channel_tabs, nút "Thêm vào danh sách" có trạng thái "Đang thêm…"), toast kết quả theo §7.6, dòng trạng thái source đang lấy.
   - Chip lọc (Tất cả/Đang chờ/Đã xong/Gặp lỗi), ô tìm (hx-trigger="input changed delay:400ms"), phân trang, nút theo bảng hành động §5.7.
   - Modal xác nhận bằng Alpine (KHÔNG window.confirm/alert/prompt) cho: xóa các video đã xong, xóa phiên đăng nhập; còn lại KHÔNG hỏi lại. Modal khóa tiêu điểm, Esc đóng, trả tiêu điểm.
   - Drawer "Phiên đăng nhập YouTube" §5.9: trạng thái, chọn tệp + "Cập nhật" (multipart PUT), "Xóa phiên đăng nhập", mục gấp "Cách lấy tệp cookies.txt".
   - Ảnh bìa §5.4 từ i.ytimg.com (trình duyệt tải) có onerror → khung dự phòng.
   - Định dạng số/ngày/thời lượng/ETA theo §7.7 bằng Intl (vi-VN), không thêm thư viện.
5. Responsive: kiểm tra bố cục ở 390px và 1280px theo §4; không cuộn ngang; mục tiêu bấm ≥44px; focus ring rõ; tôn trọng prefers-reduced-motion.
6. Test:
   - tests/unit/test_ui_copy.py và tests/unit/test_ui_rules.py ĐÚNG như UI_DESIGN_RULES.md §9.4 (quét lớp cấm, emoji, thuật ngữ kỹ thuật trong văn bản hiển thị, cỡ chữ <14px, tương phản màu).
   - tests/integration/test_pages.py: GET / yêu cầu auth (303); sau login có #stats, #jobs-table, #active-job, #toasts, #modal, #drawer và <script id="ui-copy">; /ui/jobs lọc đúng;
     XSS (tiêu đề `<script>alert(1)</script>` hiển thị đã escape); /ui/jobs/{id} có khối giải thích lỗi thân thiện (không in mã lỗi thô ngoài mục "Thông tin kỹ thuật"); job failed hiển thị đúng tiêu đề từ ERROR_COPY.
7. Nếu có công cụ chụp màn hình: chụp 1280px và 390px, tự đối chiếu checklist §9.5 lượt 2; nếu không, ghi rõ "chưa kiểm tra bằng mắt".

RÀNG BUỘC: Không build step; không thêm file JS/CSS nào khác ngoài app.js (Tailwind qua CDN, style nhỏ inline trong base.html); chỉ dùng token màu §3.1; không emoji/gradient/kính mờ/IN HOA/animate-*;
không nhúng secret vào HTML; mọi hành động qua API đã có; câu chữ chỉ lấy từ app/ui_copy.py.

DEFINITION OF DONE:
[ ] make lint sạch; make test xanh (gồm test_ui_copy, test_ui_rules, test_pages).
[ ] Mọi mục trong checklist UI_DESIGN_RULES.md §10 đạt (tự đánh dấu từng mục trong báo cáo).
[ ] Thủ công (UPLOAD_BACKEND=dummy): đăng nhập → dán 5 URL + 1 URL kênh → danh sách cập nhật không cần F5; thanh % chạy mượt; chip lọc đổi số trong ≤2s.
[ ] Tạm dừng → chip/nút đổi + câu "Sẽ dừng sau video này"; tạm dừng tự động → banner đúng tiêu đề/nội dung theo lý do; Tiếp tục hoạt động.
[ ] "Dừng video này" → video chuyển Gặp lỗi với tiêu đề "Đã dừng theo yêu cầu" và nút "Thử lại".
[ ] Thử lại / Thử lại tất cả video lỗi / Xóa khỏi danh sách hoạt động; xóa video đang xử lý bị chặn với thông báo tiếng Việt; hộp xác nhận nói rõ KHÔNG xóa video trên Telegram.
[ ] Lọc + tìm kiếm + phân trang đúng (AC-06); bấm tiêu đề mở chi tiết với giải thích lỗi + "Nên làm" + nút đúng (AC-11, AC-23).
[ ] Phiên đăng nhập YouTube: tệp sai → toast lỗi §7.6; tệp đúng → trạng thái cập nhật (AC-17).
[ ] Chỉ MỘT nút nền brand mỗi màn hình; chỉ MỘT điểm nhấn (thẻ "Đang xử lý"); không bảng nhiều cột; không chữ <14px; không cuộn ngang ở 390px.
[ ] Bàn phím: Tab/Enter/Esc dùng được toàn bộ; modal/drawer khóa tiêu điểm (AC-25). DevTools: không lỗi console; chỉ 1 kết nối EventSource.
Báo cáo cuối: như AGENTS.md §8, kèm bảng token đã dùng, danh sách màn hình, và trạng thái kiểm tra bằng mắt (đã chụp / chưa).
```

---

## PHASE 6 — Bảo mật, Self-healing & Dockerize

```text
BỐI CẢNH: Dự án "YT-to-TG Archiver" (repo yt-to-tg-archiver): web app FastAPI chạy 1 process, tự tải video YouTube
(yt-dlp) về VPS rồi upload lên Telegram Channel (Telethon, Bot Token), xóa file tạm, sang video kế tiếp.
RÀNG BUỘC CỨNG: VPS 1 vCPU, ~1GB RAM trống (container mem_limit 512m, cpus 0.6, memswap_limit 768m), ổ cứng nhỏ → concurrency=1,
SQLite, KHÔNG Redis/Celery/Node, KHÔNG re-encode, KHÔNG nạp file vào RAM, dọn tmp trong finally.
TÀI LIỆU: Đọc AGENTS.md, docs/SRS.md (§2.4, §2.6, §3.2–§3.3, §6), docs/SYSTEM_DESIGN.md (§5, §8–§11),
docs/DEPLOYMENT_AND_OPS.md (§2, §7–§9), docs/TECH_STACK.md (§1, §7).
TRẠNG THÁI HIỆN TẠI: Phase 1–5 đã xong: worker, uploader, API, SSE, UI hoạt động cục bộ.

NHIỆM VỤ — PHASE 6: Siết bảo mật, hoàn thiện tự phục hồi, đóng gói Docker/systemd.

LÀM CÁC VIỆC SAU:
A. BẢO MẬT
1. auth.py: giới hạn đăng nhập sai 5 lần/15 phút/IP (in-memory, dọn mục hết hạn; IP lấy từ request.client.host, và X-Forwarded-For CHỈ khi nguồn là 127.0.0.1) → 429 RATE_LIMITED
   kèm Retry-After; thông báo trên login.html. Thêm độ trễ nhỏ (≈300ms) khi sai mật khẩu; username & password đều so sánh hằng thời gian.
2. Middleware CSRF theo Origin/Host: mọi POST/PUT/PATCH/DELETE nếu có header Origin mà host khác Host (hoặc X-Forwarded-Host) → 403 CSRF_ORIGIN_MISMATCH. Test cả có/không Origin.
3. Security headers middleware: X-Content-Type-Options: nosniff, X-Frame-Options: DENY, Referrer-Policy: same-origin, Cache-Control: no-store cho /api/* và trang HTML đã đăng nhập;
   (không đặt CSP chặt vì dùng CDN; ghi chú trong docs/DECISIONS.md).
4. Rà soát: không log secret/cookies/hash (viết test quét log capture); file cookies/session/db có quyền 0600/0700 khi tạo; CORS KHÔNG bật.
B. SELF-HEALING
5. lifespan (main.py) theo SYSTEM_DESIGN §10.1: validate settings → init_db → PRAGMA quick_check → wipe_tmp → recover_jobs → prune_logs(30 ngày) → connect Telegram → cảnh báo cryptg/JS runtime/ffmpeg → SystemSampler → WorkerManager.
   Shutdown §10.3: stop worker (hủy job → pending, xóa tmp), client.disconnect(), đóng SSE, checkpoint WAL.
6. Quét orphan trước mỗi claim (cleanup.sweep_orphans) và cảnh báo log; kiểm tra `kill -9` giữa lúc "downloading" và "uploading" bằng test tích hợp (mô phỏng: tạo DB ở trạng thái đó + tmp rác → khởi động lifespan → pending, tmp rỗng).
7. app/cli.py: backup-db (sqlite3 Connection.backup → data/backups/archiver-<UTC>.db, giữ 7 bản mới nhất), scripts/backup_db.sh gọi lệnh này.
C. DOCKER / SYSTEMD
8. Dockerfile, scripts/entrypoint.sh (nice 19 + ionice -c3 có fallback), docker-compose.yml, .dockerignore: ĐÚNG như SYSTEM_DESIGN §9.1–§9.3
   (multi-stage lấy ffmpeg/ffprobe và deno; chạy user UID 1000; cpus 0.6; mem_limit 512m; memswap_limit 768m; pids_limit 200; init: true; healthcheck /healthz; log xoay vòng; bind 127.0.0.1:8080).
   Kiểm tra tag image tồn tại; nếu mwader/static-ffmpeg hoặc denoland/deno:bin-<ver> không có tag đó, chọn tag gần nhất còn tồn tại và ghi vào docs/DECISIONS.md.
9. deploy/nginx.conf.example, deploy/Caddyfile.example, deploy/yt-tg-archiver.service.example theo DEPLOYMENT_AND_OPS §8 và SYSTEM_DESIGN §9.4.
10. scripts/smoke_test.sh: chờ /healthz, đăng nhập bằng curl (cookie jar), GET /api/system, GET /api/worker, POST enqueue 1 URL giả, in kết quả; mã thoát ≠0 nếu bước nào lỗi.
11. Makefile: build/up/down/restart/logs/ps/update-ytdlp/backup/hash-password/verify-telegram chạy qua docker compose như DEPLOYMENT_AND_OPS.
12. README.md ở root repo: giới thiệu, yêu cầu, cách chạy nhanh, trỏ tới docs/.
13. Test: test_security.py (rate limit, CSRF, headers, 401), test_recovery.py (mục 6), test_lifespan.py (quick_check lỗi → log CRITICAL, app vẫn trả /healthz).

RÀNG BUỘC: Không chạy container root; không mở cổng ra 0.0.0.0 ở host; không đưa secret vào image (chỉ qua .env/env_file); .dockerignore loại .env, data, tmp, .git, tests.

DEFINITION OF DONE:
[ ] make lint sạch; make test xanh.
[ ] `docker compose build` thành công; `docker compose up -d` → container healthy; `scripts/smoke_test.sh` thành công.
[ ] `docker inspect` xác nhận NanoCpus≈0.6e9, Memory=512MiB, MemorySwap=768MiB, PidsLimit=200, User=1000 (hoặc app), cổng bind 127.0.0.1.
[ ] `docker top`/`ps -o ni,cls` cho thấy tiến trình uvicorn nice=19 (và ionice idle nếu hỗ trợ).
[ ] /api/system: ytdlp_version, js_runtime.available=true, ffmpeg_available=true, cryptg=true (trong image).
[ ] Sai mật khẩu 6 lần → lần thứ 6 nhận 429; POST với Origin lạ → 403.
[ ] Mô phỏng kill -9 container khi job đang uploading (dùng DummyUploader chậm) → `docker compose up` lại: job về pending, tmp rỗng, hoàn tất sau đó (AC-18).
[ ] `docker compose stop` hoàn tất < 60s và job dở về pending, không file sót trong ./tmp.
[ ] Log không chứa TG_BOT_TOKEN/SESSION_SECRET/nội dung cookies (test).
Báo cáo cuối: như AGENTS.md §8, kèm kết quả docker inspect và smoke_test.
```

---

## PHASE 7 — Test, Verify & Nghiệm thu

```text
BỐI CẢNH: Dự án "YT-to-TG Archiver" (repo yt-to-tg-archiver): web app FastAPI chạy 1 process, tự tải video YouTube
(yt-dlp) về VPS rồi upload lên Telegram Channel (Telethon, Bot Token), xóa file tạm, sang video kế tiếp.
RÀNG BUỘC CỨNG: VPS 1 vCPU, ~1GB RAM trống (container mem_limit 512m, cpus 0.6), ổ cứng nhỏ → concurrency=1, KHÔNG re-encode,
KHÔNG nạp file vào RAM, dọn tmp trong finally.
TÀI LIỆU: Đọc AGENTS.md, docs/BUSINESS_ANALYSIS.md (§5–§6), docs/SRS.md (TOÀN BỘ), docs/DEPLOYMENT_AND_OPS.md (§7, §9, §11).
TRẠNG THÁI HIỆN TẠI: Phase 1–6 đã xong; hệ thống chạy trong Docker.

NHIỆM VỤ — PHASE 7: Kiểm chứng toàn diện theo tiêu chí nghiệm thu, vá lỗi, chốt bàn giao. KHÔNG thêm tính năng mới.

LÀM CÁC VIỆC SAU:
1. Ma trận truy vết: tạo docs/VERIFICATION.md với bảng AC-01..AC-22 và FR/NFR chính → file test hoặc bước kiểm tra thủ công → kết quả (PASS/FAIL/N-A). Thiếu test tự động thì viết bổ sung.
2. Test tổng hợp: chạy `pytest -q --cov=app` (cần pytest-cov: thêm vào requirements-dev.txt); mục tiêu độ phủ ≥70% cho urls, errors, repo, downloader.choose_format, media.build_caption, auth.
   Thêm test e2e (UPLOAD_BACKEND=dummy): enqueue 10 job giả (fetch_info/download monkeypatch) → tất cả done, max(count_active)<=1, tmp rỗng, thứ tự theo priority/id,
   pause giữa chừng, retry, cancel, restart giả lập (tạo lại lifespan trên cùng DB).
3. Audit tuân thủ "Quy tắc tuyệt đối" (AGENTS.md §9) bằng script scripts/audit.sh (grep/ruff) và đính kết quả vào VERIFICATION.md:
   - không có libx264/libx265/shell=True/`print(`(ngoài cli.py)/eval/exec/|safe; không f-string SQL; không SQL ngoài repo.py/db.py;
   - mọi route (trừ /login, /healthz) có require_auth (viết test duyệt app.routes);
   - uvicorn --workers 1 trong entrypoint và systemd; không import redis/celery/psycopg;
   - UI: chạy `pytest tests/unit/test_ui_rules.py tests/unit/test_ui_copy.py`; grep thủ công `gradient|backdrop|uppercase|animate-|font-mono` trong app/templates để chắc chắn đúng ngoại lệ; đính kết quả vào VERIFICATION.md (AC-23, AC-24);
   - không có đọc file media vào RAM (grep `.read()` trên path media), Telethon nhận str path.
4. Kiểm tra tài nguyên (docker): script scripts/measure.sh lấy mẫu `docker stats --no-stream` mỗi 5s trong lúc chạy ≥10 phút (dùng DummyUploader với file giả ≥200MB hoặc thật nếu có token),
   ghi RSS/CPU max & avg vào VERIFICATION.md; đối chiếu NFR-01..NFR-03, AC-19..AC-21; kiểm tra OOMKilled=false.
5. Kiểm tra chống tràn ổ: test mô phỏng free disk thấp (monkeypatch disk_free_bytes) → LOW_DISK pause; DISK_HARD_STOP giữa lúc tải → hủy + INSUFFICIENT_DISK + tmp sạch.
6. Kiểm thử thực tế có hướng dẫn (ghi checklist cho người dùng, không tự chạy nếu thiếu token/cookies):
   0) Duyệt giao diện bằng mắt ở 1280px và 390px theo UI_DESIGN_RULES.md §10 (AC-23..AC-25): đọc thử từng lỗi bằng cách tạo job giả với mỗi error_code, kiểm tra câu chữ thân thiện + nút đúng.
   a) 1 video ngắn → done, xem được trên Telegram, thumbnail/duration đúng, caption có #yt_<ID>.
   b) 3 video lẫn lộn (1 dài >60 phút, 1 shorts, 1 age-restricted/private) → kết quả đúng mã lỗi/ hạ bậc độ phân giải như SRS.
   c) 20 video qua đêm; sáng kiểm tra: tmp rỗng, RAM/CPU trong ngưỡng, thống kê khớp.
   d) Kill VPS/container giữa lúc uploading → tự phục hồi (AC-18).
7. Dọn dẹp bàn giao: cập nhật README.md (cách chạy, vận hành), docs/DECISIONS.md, docs/SPEC_ISSUES.md (các mâu thuẫn/điểm lệch đã gặp và cách xử lý),
   requirements.lock (pip freeze bản đã kiểm thử, chỉ để tham khảo), kiểm tra .gitignore không để lọt .env/data/tmp.
8. Sửa mọi lỗi phát hiện (tối thiểu thay đổi, kèm test hồi quy); KHÔNG đổi hợp đồng (tên bảng/cột/endpoint/status/error_code).

DEFINITION OF DONE (nghiệm thu cuối):
[ ] make lint sạch; make test xanh; độ phủ đạt mục tiêu.
[ ] docs/VERIFICATION.md đủ AC-01..AC-22, mọi mục PASS (hoặc ghi rõ lý do N/A cho mục cần dịch vụ thật và hướng dẫn người dùng tự kiểm).
[ ] scripts/audit.sh thành công (mã thoát 0), không vi phạm quy tắc tuyệt đối.
[ ] Số đo tài nguyên: RSS idle ≤150MB, đang chạy ≤300MB (đỉnh ≤450MB), CPU trung bình ≤60% 1 core, không OOMKilled.
[ ] E2E: 10 job → done; tại mọi thời điểm ≤1 job active; tmp/ rỗng; DB không còn job kẹt sau restart giả lập.
[ ] README và docs cập nhật; repo sạch (git status không có file nhạy cảm).
Báo cáo cuối: bảng tóm tắt VERIFICATION, các rủi ro còn lại, và checklist thủ công người dùng cần làm (cookies, token, test thật).
```

---

## Phụ lục — Prompt tái sử dụng

### A. Sửa lỗi theo spec
```text
Đọc AGENTS.md và các file docs liên quan. Lỗi: <mô tả + log/traceback>. Hãy: (1) xác định nguyên nhân gốc, (2) viết test tái hiện (phải FAIL trước khi sửa),
(3) sửa tối thiểu, không đổi tên bảng/cột/endpoint/status/error_code, (4) chạy make lint && make test, (5) báo cáo nguyên nhân, thay đổi, kết quả test.
Không mở rộng phạm vi.
```

### B. Rà soát tuân thủ trước khi merge
```text
Rà soát toàn repo theo "QUY TẮC TUYỆT ĐỐI" trong AGENTS.md §9 và các NFR trong docs/SRS.md §3. Với mỗi quy tắc: lệnh/grep đã dùng, kết quả, file:dòng vi phạm (nếu có).
Sau đó đề xuất bản vá tối thiểu cho từng vi phạm. Không sửa tính năng.
```

### C. Tiếp tục phiên bị gián đoạn
```text
Đọc AGENTS.md. Xem `git log --oneline` và `git status` để biết phase đang làm dở. Đối chiếu với DoD của phase hiện tại trong docs/EXECUTION_PROMPTS.md,
liệt kê mục đã/chưa đạt, rồi hoàn thành các mục còn thiếu theo đúng phạm vi phase đó. Chạy make lint && make test và báo cáo.
```
