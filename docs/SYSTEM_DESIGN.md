# SYSTEM_DESIGN — Thiết kế hệ thống

## 1. Kiến trúc tổng thể

```mermaid
flowchart LR
    subgraph Browser["Trình duyệt Admin"]
        UI["HTML + HTMX + Alpine + Tailwind CDN"]
    end

    subgraph VPS["VPS 1 vCPU / 512MB giới hạn container"]
        RP["Nginx / Caddy<br/>HTTPS + proxy_buffering off"]
        subgraph Proc["1 process Python: uvicorn --workers 1"]
            API["FastAPI<br/>REST + HTML + SSE"]
            BUS["EventBus<br/>pub/sub trong RAM"]
            WM["WorkerManager<br/>asyncio task, concurrency=1"]
            PIPE["Pipeline<br/>download - probe - upload - cleanup"]
            DB[("SQLite WAL<br/>data/archiver.db")]
        end
        YT["yt-dlp<br/>thread executor x1"]
        JS["JS runtime<br/>Deno subprocess ngắn"]
        FF["ffmpeg / ffprobe<br/>subprocess, nice 19"]
        TMP[("tmp/job_ID/<br/>file tạm")]
        COOK[("data/cookies.txt")]
    end

    YTB["YouTube"]
    TG["Telegram MTProto<br/>Channel lưu trữ"]

    UI -->|"HTTPS"| RP --> API
    UI -.->|"SSE /api/events"| RP
    API <--> DB
    API --> BUS
    WM --> PIPE
    PIPE --> YT --> YTB
    YT --> JS
    YT --> TMP
    PIPE --> FF --> TMP
    PIPE -->|"Telethon send_file"| TG
    PIPE --> DB
    PIPE --> BUS
    COOK --> YT
    BUS -->|"SSE stream"| API
```

### Trách nhiệm module (`app/`)

| Module | Trách nhiệm |
|--------|-------------|
| `main.py` | App factory, `lifespan`: init DB, recovery, khởi động `WorkerManager`, `SystemSampler`, Telethon; shutdown an toàn |
| `config.py` | `Settings` (pydantic-settings) đọc `.env`; validate (EC-14) |
| `db.py` | Kết nối aiosqlite, PRAGMA, migrate bằng `user_version`, helper transaction |
| `repo.py` | Toàn bộ truy vấn SQL (jobs, sources, job_logs, app_state). **Không SQL ngoài file này** |
| `schemas.py` | Pydantic model request/response |
| `errors.py` | `AppError(code, message, retryable)`, bảng mã lỗi, `classify_ytdlp_error()` |
| `urls.py` | Phân loại & chuẩn hóa URL (thuần hàm, dễ test) |
| `events.py` | `EventBus`, định dạng SSE, throttle |
| `auth.py` | scrypt hash/verify, rate-limit đăng nhập, dependency `require_auth`, kiểm tra Origin |
| `system.py` | Đọc disk/RSS/load, trạng thái cookies, kiểm tra JS runtime & cryptg |
| `cli.py` | `hash-password`, `verify-telegram`, `check-env`, `backup-db` |
| `worker/manager.py` | Vòng lặp worker, pause/resume, recovery, circuit breaker, cooldown |
| `worker/pipeline.py` | `process_job()` điều phối 1 job |
| `worker/extractor.py` | Liệt kê channel/playlist (`extract_flat`) |
| `worker/downloader.py` | `fetch_info()`, `choose_format()`, `download()` (yt-dlp) |
| `worker/media.py` | `probe()`, `make_thumbnail()`, `build_caption()` |
| `worker/uploader.py` | `TelegramUploader` (Telethon), xử lý FloodWait |
| `worker/dummy_uploader.py` | `DummyUploader` cho dev/test (`UPLOAD_BACKEND=dummy`) |
| `worker/cleanup.py` | Dọn tmp, kiểm tra dung lượng |
| `routers/*` | Auth, pages (HTML + partial), jobs, worker, system, settings, events (SSE) |

## 2. Cấu trúc thư mục runtime

```
/app (container)  ~  ./ (repo trên VPS)
├── data/                     # volume bền vững (backup được)
│   ├── archiver.db           # (+ -wal, -shm)
│   ├── archiver_bot.session  # Telethon session của bot
│   └── cookies.txt           # tùy chọn, 0600
└── tmp/                      # volume tạm, có thể xóa bất cứ lúc nào
    └── job_<id>/             # chỉ tồn tại khi job đang chạy
        ├── cookies.txt       # bản sao cookies cho job (yt-dlp có thể ghi lại)
        ├── <ID>.f136.mp4     # stream rời (yt-dlp, tự xóa sau merge)
        ├── <ID>.f140.m4a
        ├── <ID>.mp4          # file đã ghép
        └── thumb.jpg
```

## 3. Vòng đời Job (State Machine)

```mermaid
stateDiagram-v2
    [*] --> pending : enqueue
    pending --> downloading : worker claim (UPDATE ... WHERE status='pending')
    downloading --> uploading : tải + merge + probe xong
    uploading --> done : send_file OK, lưu message_id
    downloading --> pending : lỗi retryable, attempts < max (next_attempt_at = backoff)
    uploading --> pending : lỗi retryable, attempts < max
    downloading --> failed : lỗi non-retryable / hết lượt / CANCELLED
    uploading --> failed : lỗi non-retryable / hết lượt / CANCELLED
    failed --> pending : Retry thủ công (attempts = 0)
    downloading --> pending : recovery khi khởi động (không tăng attempts)
    uploading --> pending : recovery khi khởi động (không tăng attempts)
    done --> [*]
```

Bảng chuyển trạng thái hợp lệ (mọi chuyển khác PHẢI bị từ chối ở `repo.py`):

| Từ | Sang | Điều kiện | Cột thay đổi |
|----|------|-----------|--------------|
| `pending` | `downloading` | Claim nguyên tử | `attempts+1`, `started_at`, `phase_detail='extracting'`, `progress_percent=0` |
| `downloading` | `uploading` | File sẵn sàng | `progress_percent=0`, `phase_detail=NULL`, `file_size_bytes` |
| `uploading` | `done` | Có message | `telegram_*`, `finished_at`, `progress_percent=100`, xóa lỗi |
| `downloading`/`uploading` | `pending` | Retryable & `attempts < max_attempts` | `error_code`, `error_message`, `next_attempt_at` |
| `downloading`/`uploading` | `failed` | Non-retryable / hết lượt / cancel | `error_code`, `error_message`, `finished_at` |
| `downloading`/`uploading` | `pending` | Recovery/shutdown | `attempts-1` nếu đã `+1` trong lần claim bị gián đoạn; `phase_detail=NULL` |
| `failed` | `pending` | Retry thủ công | `attempts=0`, xóa lỗi, `next_attempt_at=NULL` |

> `attempts` được tăng lúc claim. Với recovery/shutdown, đặt lại `attempts = MAX(attempts-1, 0)` để "chưa tính lần chạy bị gián đoạn".

### Trạng thái Worker (khác với trạng thái Job)
`idle` (không có job) · `busy` (đang xử lý) · `cooldown` (nghỉ giữa 2 job) · `pausing` (đã Pause, chờ job hiện tại xong) · `paused`.

## 4. Pipeline xử lý một job

```mermaid
sequenceDiagram
    autonumber
    participant M as WorkerManager
    participant R as repo/SQLite
    participant P as Pipeline
    participant Y as yt-dlp thread
    participant F as ffmpeg/ffprobe
    participant T as Telethon
    participant B as EventBus
    M->>R: claim_next_job()
    R-->>M: job (downloading)
    M->>P: process_job(job)
    P->>Y: fetch_info (download=False)
    Y-->>P: info (formats, duration)
    P->>P: choose_format (ladder + disk + size)
    P->>Y: download(format_id) + progress hook
    Y-->>B: progress (downloading) ≤1/s
    Y-->>P: file đã ghép (-c copy)
    P->>F: ffprobe + thumbnail
    F-->>P: duration, w, h, thumb.jpg
    P->>R: status = uploading
    P->>T: send_file(path, thumb, streaming)
    T-->>B: progress (uploading) ≤1/s
    T-->>P: Message (id)
    P->>R: mark_done(message_id, link)
    P->>P: finally rmtree tmp/job_ID
    P-->>M: kết quả
    M->>M: cooldown ngẫu nhiên → vòng tiếp
```

## 5. Cơ chế Concurrency = 1

Ba lớp bảo đảm:

1. **Một uvicorn worker, một event loop, một `WorkerManager` task** (tạo trong `lifespan`). Không `--workers > 1`, không `--reload` ở production.
2. **Vòng lặp tuần tự**: `await process_job()` rồi mới lấy job kế tiếp; không `create_task` song song cho job.
3. **Claim nguyên tử trong DB** + chỉ mục logic: `claim_next_job()` chạy trong một transaction, và `repo` kiểm tra `SELECT COUNT(*) FROM jobs WHERE status IN ('downloading','uploading')` = 0 trước khi claim (phòng trường hợp lệch dữ liệu).

Khung `WorkerManager` (pseudo-code chuẩn):

```python
class WorkerManager:
    def __init__(self, settings, repo, bus, pipeline):
        self._wake = asyncio.Event()          # đánh thức khi có job mới / resume
        self._stop = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._job_task: asyncio.Task | None = None
        self._cancel_reason: str | None = None   # 'user' | 'shutdown'
        self.state = "idle"
        self._yt_blocks = 0

    async def start(self):
        await self.recover()                     # §10
        self._task = asyncio.create_task(self._run(), name="worker-loop")

    async def _run(self):
        while not self._stop.is_set():
            if await repo.is_paused():
                self._set_state("paused"); await self._wait_wake(); continue
            if disk_free_mb() < settings.min_free_disk_mb:
                await self.auto_pause("LOW_DISK"); continue
            job = await repo.claim_next_job()    # None nếu không có / chưa tới next_attempt_at
            if job is None:
                self._set_state("idle"); await self._wait_wake(timeout=30); continue
            self._set_state("busy")
            self._job_task = asyncio.create_task(self.pipeline.process_job(job))
            try:
                await self._job_task             # tuần tự tuyệt đối
            except asyncio.CancelledError:
                if self._stop.is_set(): break
            finally:
                self._job_task = None
            await self._after_job(job)           # circuit breaker, auto-pause, cooldown
    async def cancel_current(self, job_id): ...
    async def stop(self):                        # SIGTERM
        self._stop.set(); self._cancel_reason = "shutdown"
        if self._job_task: self._job_task.cancel()
        await asyncio.wait_for(self._task, timeout=45)
```

`_wait_wake(timeout)` ngủ đến khi `enqueue/retry/resume` gọi `manager.wake()` hoặc hết timeout (để job có `next_attempt_at` đến hạn được lấy).

Cooldown: `random.uniform(JOB_COOLDOWN_MIN_SEC, JOB_COOLDOWN_MAX_SEC)` giây, ngủ theo từng bước 1s để phản ứng nhanh khi Pause/Stop; `state='cooldown'`.

Chạy yt-dlp: `loop.run_in_executor(ytdlp_executor, ...)` với `ThreadPoolExecutor(max_workers=1)`. Hook tiến độ chạy trong thread → phải dùng `loop.call_soon_threadsafe(...)` để publish SSE. Cancel: `threading.Event` được hook kiểm tra, ném `DownloadCancelled`.

## 6. Thuật toán chọn format (`choose_format`)

```python
@dataclass
class FormatPlan:
    format_id: str            # "136+140" hoặc "18"
    height: int
    est_bytes: int | None
    merge_ext: str            # "mp4" | "mkv"
    is_streamable: bool

def choose_format(info, *, ladder, max_bytes, free_bytes, safety_bytes) -> FormatPlan:
    fmts = info["formats"]; dur = info.get("duration") or 0
    def size(f):  # ước lượng byte
        return f.get("filesize") or f.get("filesize_approx") or (
            int(f["tbr"] * 1000 / 8 * dur) if f.get("tbr") and dur else None)
    audios = [f for f in fmts if f.get("vcodec") == "none"
              and (f.get("acodec") or "").startswith("mp4a") and f.get("ext") == "m4a"
              and (f.get("abr") or 0) <= 160]
    audio = max(audios, key=lambda f: ((f.get("language_preference") or -1), f.get("abr") or 0), default=None)
    avc_v = [f for f in fmts if (f.get("vcodec") or "").startswith("avc1")
             and f.get("acodec") in (None, "none") and f.get("height")]
    prog  = [f for f in fmts if (f.get("vcodec") or "").startswith("avc1")
             and (f.get("acodec") or "").startswith("mp4a") and f.get("height")]
    reasons = set()
    for h in ladder:                                   # 720, 480, 360, 240
        cands = [f for f in avc_v if f["height"] <= h]
        if cands and audio:
            v = max(cands, key=lambda f: (f["height"], f.get("tbr") or 0))
            sv, sa = size(v), size(audio)
            est = (sv + sa) if sv and sa else None
            fid, ext = f"{v['format_id']}+{audio['format_id']}", "mp4"
        else:
            pc = [f for f in prog if f["height"] <= h]
            if not pc: continue
            v = max(pc, key=lambda f: (f["height"], f.get("tbr") or 0))
            est, fid, ext = size(v), v["format_id"], "mp4"
        if est is not None and est > max_bytes:            reasons.add("FILE_TOO_LARGE"); continue
        if est is not None and est * 2.1 + safety_bytes > free_bytes:
                                                           reasons.add("INSUFFICIENT_DISK"); continue
        if est is None and free_bytes < 2 * max_bytes + safety_bytes:   # không biết size → bảo thủ
                                                           reasons.add("INSUFFICIENT_DISK"); continue
        return FormatPlan(fid, v["height"], est, ext, True)
    if reasons:   # có ứng viên nhưng bị loại vì size/disk
        raise AppError("INSUFFICIENT_DISK" if reasons == {"INSUFFICIENT_DISK"} else "FILE_TOO_LARGE", ...)
    return fallback_non_h264(...)   # FR-25: ≤480p mọi codec → mkv, is_streamable=False;
                                    # nếu cũng không có → AppError("NO_COMPATIBLE_FORMAT")
```

Quy tắc bổ sung: nếu `est is None` thì dựa vào `max_filesize` + hook hủy giữa chừng (EC-02). `choose_format` PHẢI thuần hàm (nhận dict, trả `FormatPlan`) để unit-test không cần mạng.

## 7. SSE realtime

### Luồng
```mermaid
sequenceDiagram
    participant UI as Trình duyệt
    participant API as GET /api/events
    participant BUS as EventBus
    participant W as Worker/Pipeline
    UI->>API: EventSource kết nối (cookie session)
    API->>BUS: subscribe() (từ chối 503 nếu > SSE_MAX_CLIENTS)
    API-->>UI: event hello (snapshot: worker, active job, stats, system)
    loop mỗi sự kiện
        W->>BUS: publish("progress" | "job_update" | ...)
        BUS-->>API: queue.get()
        API-->>UI: id/event/data
    end
    API-->>UI: ": ping" mỗi 15s
    UI-->>API: đóng tab → unsubscribe
```

### EventBus
- `publish(event: str, data: dict)` đồng bộ, an toàn gọi trong event loop; từ thread khác dùng `loop.call_soon_threadsafe(bus.publish, ...)`.
- Mỗi client có `asyncio.Queue(maxsize=200)`. Khi đầy: bỏ sự kiện `progress` cũ nhất; nếu vẫn đầy → ngắt client (UI tự reconnect).
- Throttle `progress`: ≤ 1 event/giây/job và chỉ khi `percent` đổi ≥ 0.1 hoặc `phase` đổi (`ProgressReporter`). Tốc độ = trung bình trượt 5 giây.
- Không replay: client kết nối lại nhận `hello` mới (snapshot đủ để dựng lại UI). `Last-Event-ID` bị bỏ qua.
- Response header: `Content-Type: text/event-stream`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`, `Connection: keep-alive`; thêm `retry: 3000`.
- Danh sách event và payload: `DATABASE_AND_API.md` §5.

### UI
- Một `EventSource` duy nhất do Alpine quản lý. `progress` → cập nhật thanh % trực tiếp (không swap HTML).
- `job_update` / `stats` / `source_update` → `htmx.trigger('#jobs-table','refresh')`, `htmx.trigger('#stats','refresh')` (debounce 500ms).
- `system` → cập nhật ô disk/RAM. `worker` → banner/nút Pause/Resume.

## 8. Quản lý ổ cứng & dọn file tạm

### Quy tắc
| Thời điểm | Hành động |
|-----------|-----------|
| Khởi động | Xóa sạch mọi thứ trong `tmp/` (FR-30) |
| Trước khi claim | Nếu `free < MIN_FREE_DISK_MB` → auto-pause `LOW_DISK` |
| Trước khi tải | `choose_format` kiểm tra `est*2.1 + DISK_SAFETY_MB <= free` |
| Trong lúc tải/ghép | Mỗi ≥5s kiểm tra `free < DISK_HARD_STOP_MB` → hủy, dọn, `INSUFFICIENT_DISK` |
| `finally` mỗi job | `shutil.rmtree(tmp/job_<id>, ignore_errors=True)` (bọc `asyncio.shield`) |
| Trước mỗi claim | Quét `tmp/`: mọi thư mục `job_*` không thuộc job đang chạy → xóa (orphan) |
| Mỗi 5s | `SystemSampler` publish `system` (disk free/total, `tmp` size, RSS, load) |

### Công thức
```
free   = shutil.disk_usage(TMP_DIR).free
need   = est_bytes * 2.1 + DISK_SAFETY_MB * 1MiB      # 2.1 vì đỉnh = stream rời + file ghép
điều kiện chấp nhận: est_bytes <= MAX_FILE_SIZE_MB * 1MiB  và  need <= free
```
Ngưỡng mặc định: `MIN_FREE_DISK_MB=1024`, `DISK_SAFETY_MB=300`, `DISK_HARD_STOP_MB=200`.
> Nếu ổ cứng thật sự rất nhỏ (ví dụ chỉ trống 3GB), hạ `MAX_FILE_SIZE_MB` xuống ~`(free - 500MB) / 2.1` để thuật toán không bao giờ hứa hẹn quá sức.

## 9. Triển khai: Docker Compose & systemd

### 9.1 `Dockerfile`
```dockerfile
# syntax=docker/dockerfile:1
# Kiểm tra tag tồn tại trước khi build; có thể thay bằng ffmpeg từ apt.
FROM mwader/static-ffmpeg:7.1 AS ffmpeg
FROM denoland/deno:bin-2.6.0 AS deno

FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 TZ=UTC
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates util-linux \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ffmpeg /ffmpeg /ffprobe /usr/local/bin/
COPY --from=deno /deno /usr/local/bin/deno

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
RUN useradd -u 1000 -m app && mkdir -p /app/data /app/tmp && chown -R app:app /app
COPY --chown=app:app app ./app
COPY --chown=app:app scripts ./scripts
RUN chmod +x scripts/entrypoint.sh
USER app
EXPOSE 8080
ENTRYPOINT ["/app/scripts/entrypoint.sh"]
```

### 9.2 `scripts/entrypoint.sh`
```sh
#!/bin/sh
set -eu
mkdir -p "${DATA_DIR:-/app/data}" "${TMP_DIR:-/app/tmp}"
PRIO="nice -n 19"
if ionice -c 3 true 2>/dev/null; then PRIO="nice -n 19 ionice -c 3"; fi
# shellcheck disable=SC2086
exec $PRIO uvicorn app.main:app --host "${APP_HOST:-0.0.0.0}" --port "${APP_PORT:-8080}" \
     --workers 1 --no-access-log --timeout-graceful-shutdown 30
```

### 9.3 `docker-compose.yml`
```yaml
services:
  archiver:
    build: .
    image: yt-to-tg-archiver:latest
    container_name: yt-tg-archiver
    restart: unless-stopped
    init: true
    env_file: .env
    environment:
      APP_HOST: "0.0.0.0"
      APP_PORT: "8080"
      DATA_DIR: /app/data
      TMP_DIR: /app/tmp
      DB_PATH: /app/data/archiver.db
      COOKIES_PATH: /app/data/cookies.txt
    ports:
      - "127.0.0.1:8080:8080"
    volumes:
      - ./data:/app/data
      - ./tmp:/app/tmp
    cpus: "0.6"
    cpu_shares: 256
    mem_limit: 512m
    memswap_limit: 768m
    pids_limit: 200
    security_opt:
      - no-new-privileges:true
    stop_grace_period: 60s
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3).status == 200 else 1)"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 30s
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
```

### 9.4 Phương án systemd (không Docker)
`/etc/systemd/system/yt-tg-archiver.service`:
```ini
[Unit]
Description=YT-to-TG Archiver
After=network-online.target
Wants=network-online.target

[Service]
User=archiver
WorkingDirectory=/opt/yt-to-tg-archiver
EnvironmentFile=/opt/yt-to-tg-archiver/.env
ExecStart=/opt/yt-to-tg-archiver/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8080 --workers 1 --no-access-log --timeout-graceful-shutdown 30
Restart=always
RestartSec=5
TimeoutStopSec=60
Nice=19
IOSchedulingClass=idle
CPUQuota=60%
MemoryMax=512M
MemorySwapMax=256M
TasksMax=200
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ReadWritePaths=/opt/yt-to-tg-archiver/data /opt/yt-to-tg-archiver/tmp

[Install]
WantedBy=multi-user.target
```
Khi dùng systemd, `.env` đặt `DATA_DIR=/opt/yt-to-tg-archiver/data`, `TMP_DIR=/opt/yt-to-tg-archiver/tmp`, và phải tự cài `ffmpeg`, `ffprobe`, `deno` vào `PATH`.

## 10. Self-healing

### 10.1 Khi khởi động (`lifespan`)
1. `Settings` validate; thiếu secret → thoát với thông báo rõ ràng.
2. `init_db()` + migrate; `PRAGMA quick_check` (lỗi → log `CRITICAL`, vẫn thoát để Admin xử lý, không tự xóa DB).
3. `wipe_tmp()` — xóa sạch `tmp/*`.
4. `recover_jobs()` — trong **một transaction**: `UPDATE jobs SET status='pending', phase_detail=NULL, speed_bps=NULL, eta_sec=NULL, progress_percent=0, attempts=MAX(attempts-1,0) WHERE status IN ('downloading','uploading')`; ghi `job_logs` `warn` "Phục hồi sau restart".
5. Prune `job_logs` > 30 ngày hoặc > 200 dòng/job.
6. Kết nối Telethon (`UPLOAD_BACKEND=telegram`); lỗi xác thực → đặt `paused` với `TELEGRAM_AUTH` (app vẫn lên để Admin sửa).
7. Ghi cảnh báo nếu thiếu `cryptg`, JS runtime, `ffmpeg`/`ffprobe`.
8. Khởi động `SystemSampler` rồi `WorkerManager` (trừ khi `app_state.worker_paused='1'`).

### 10.2 Khi chạy
- Circuit breaker YouTube (FR-34), auto-pause theo bảng §4 trong `SRS.md`.
- Backoff mũ cho lỗi tạm thời (FR-33).
- Reconnect Telethon tự động (`auto_reconnect=True`); mất kết nối giữa upload → retry nội bộ.

### 10.3 Khi tắt (SIGTERM, `docker stop`)
`stop_grace_period: 60s`: hủy job hiện tại (`cancel_reason='shutdown'`) → job về `pending`, xóa tmp, `client.disconnect()`, đóng SQLite (checkpoint WAL), đóng các SSE.

## 11. Ngân sách RAM (container 512MB)

| Thành phần | Idle | Đang xử lý | Đỉnh |
|------------|------|------------|------|
| Python + FastAPI + Jinja + pydantic | ~60MB | ~70MB | 80MB |
| Telethon (+cryptg) + session | ~25MB | ~40MB | 60MB |
| aiosqlite + cache 2MB | ~5MB | ~8MB | 15MB |
| yt-dlp (extract + download) | 0 | ~60MB | 120MB |
| Deno (giải JS challenge, thoáng qua) | 0 | 0 | ~100MB |
| ffmpeg `-c copy` / thumbnail (thoáng qua) | 0 | ~30MB | 60MB |
| SSE queues (5 × 200 sự kiện nhỏ) | <1MB | <1MB | 2MB |
| **Tổng ước tính** | **~100MB** | **~200MB** | **~370MB** (hiếm khi các đỉnh trùng nhau) |

Cache của kernel (page cache khi đọc/ghi file lớn) tính vào cgroup nhưng tự thu hồi; Telethon đọc file theo từng part 512KB.
