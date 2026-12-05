# TECH_STACK — Lựa chọn công nghệ

## 1. Bảng tổng hợp

| Lớp | Chọn | Phiên bản khuyến nghị | Lý do chọn |
|-----|------|------------------------|------------|
| Ngôn ngữ | Python | **3.12** (3.11–3.13 đều chạy) | Hệ sinh thái yt-dlp/Telethon; asyncio chín muồi |
| Web framework | FastAPI | `>=0.115,<1.0` | Async, SSE dễ, pydantic, ít RAM hơn Django |
| ASGI server | uvicorn (bản **thường**, không `[standard]`) | `>=0.32,<1.0` | Bỏ `uvloop/httptools/watchfiles` để tiết kiệm RAM & build; 1 worker đủ cho 1 admin |
| Template | Jinja2 | `>=3.1,<4` | Render HTML + partial cho HTMX |
| Form/Upload | python-multipart | `>=0.0.12` | Nhận `cookies.txt`, form đăng nhập |
| Session | itsdangerous (qua Starlette `SessionMiddleware`) | `>=2.2,<3` | Cookie ký, không cần Redis |
| Config | pydantic-settings | `>=2.6,<3` | Đọc `.env`, validate kiểu |
| DB | SQLite (WAL) + `aiosqlite` | `aiosqlite>=0.20,<1` | 1 file, ~0 RAM nền, đủ cho hàng chục nghìn job |
| Downloader | yt-dlp `[default]` | `>=2025.11.12` (**luôn dùng bản mới nhất**) | Chuẩn thực tế; extra `default` kéo theo `yt-dlp-ejs` |
| JS runtime cho yt-dlp | **Deno** (mặc định) | `>=2.3` | yt-dlp ≥ 2025.11.12 cần JS runtime ngoài để giải thử thách YouTube; Deno bật mặc định |
| Media | ffmpeg + ffprobe | `>=5.1` (khuyến nghị 7.x static) | Ghép `-c copy`, probe, thumbnail |
| Telegram | Telethon (MTProto) | `>=1.39,<2` | Upload tới ~2GB, `progress_callback`, bot token |
| Tăng tốc mã hóa | `cryptg` | `>=0.5,<1` | **Bắt buộc thực tế** trên 1 core — nếu thiếu, mã hóa AES bằng Python thuần ngốn CPU |
| Frontend | HTMX + Alpine.js + Tailwind (CDN) | htmx `2.0.4`, alpine `3.14.8`, tailwind play CDN `3.4.17` | Không build Node trên VPS. Phông **Be Vietnam Pro** (Google Fonts) và token thiết kế theo `UI_DESIGN_RULES.md` §3 |
| Realtime | SSE (`text/event-stream`) | — | 1 chiều, nhẹ hơn WebSocket, qua proxy dễ |
| Container | Docker Compose v2 | — | Giới hạn `cpus`/`mem_limit` |
| Lint/Test | ruff, pytest, pytest-asyncio, httpx | xem §3 | |

> **Phiên bản chỉ là ràng buộc tối thiểu.** Agent phải chạy `pip install -r requirements.txt` rồi `pip freeze > requirements.lock` để ghi lại bản đã kiểm thử (file tham khảo, không dùng trong build). Kiểm tra bản Telethon mới nhất bằng `pip index versions telethon` và **chỉ dùng gói `telethon` chính thức** (không dùng fork).

## 2. Lý do bỏ các phương án khác

| Phương án | Vì sao bỏ |
|-----------|-----------|
| Celery/RQ + Redis | Redis ≥ 30–60MB RAM + thêm process; 1 job tuần tự không cần broker |
| PostgreSQL | Tốn RAM nền ~100MB+; SQLite quá đủ |
| Django | Nặng hơn, không lợi gì cho app này |
| React/Vue + Node build | Cần Node/npm trên VPS, tốn RAM build; HTMX đủ dùng |
| WebSocket | Phức tạp hơn SSE, không cần 2 chiều |
| Pyrogram | Dự án gốc kém bảo trì; Telethon ổn định |
| Telegram Bot API HTTP (`sendVideo`) | Giới hạn upload 50MB (2GB chỉ với local Bot API server – thêm 1 service nặng) |
| Đăng nhập bằng tài khoản user (userbot) | Rủi ro khóa tài khoản cá nhân → dùng **bot token** |
| `ffmpeg` re-encode (libx264) | Ngốn 100% CPU hàng giờ/video → cấm |
| `passlib`/`bcrypt` | Thêm dependency; `hashlib.scrypt` trong stdlib đủ dùng |
| `psutil` | Đọc `/proc` + `shutil` + `os.getloadavg` là đủ |
| uvloop/httptools | Tiết kiệm không đáng kể cho 1 admin; tránh rủi ro build |
| Deno vs Node/QuickJS cho yt-dlp | Deno là mặc định chính thức, ít cấu hình nhất. QuickJS (`>=2023-12-9`) / quickjs-ng nhẹ hơn nhiều — tối ưu tùy chọn sau MVP qua `JS_RUNTIME=quickjs` |

## 3. File phụ thuộc

### `requirements.txt`
```text
fastapi>=0.115,<1.0
uvicorn>=0.32,<1.0
jinja2>=3.1,<4
python-multipart>=0.0.12
itsdangerous>=2.2,<3
pydantic>=2.9,<3
pydantic-settings>=2.6,<3
aiosqlite>=0.20,<1
yt-dlp[default]>=2025.11.12
telethon>=1.39,<2
cryptg>=0.5,<1
```

### `requirements-dev.txt`
```text
-r requirements.txt
pytest>=8.3,<9
pytest-asyncio>=0.24,<2
httpx>=0.27,<1
ruff>=0.7
```

### `pyproject.toml` (rút gọn)
```toml
[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "ASYNC", "S", "C4", "SIM"]
ignore = ["S101"]          # cho phép assert trong test

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
addopts = '-m "not network"'          # test dùng mạng thật bị bỏ qua mặc định
markers = ["network: cần mạng/YouTube/Telegram thật, chỉ chạy thủ công"]
```
> Phase 7 thêm `pytest-cov` vào `requirements-dev.txt` để đo độ phủ.

## 4. Cấu hình yt-dlp cụ thể

### 4.1 Nguyên tắc
- Gọi qua **Python API** (`yt_dlp.YoutubeDL`) trong thread riêng (`asyncio.to_thread` với executor `max_workers=1`), không spawn subprocess `yt-dlp` để tiết kiệm RAM và lấy progress hook trực tiếp.
- **Không** dựa vào chuỗi `-S "filesize<1.9G,res:720"` (cú pháp `-S` không phải bộ lọc cứng). Thay vào đó: `extract_info(download=False)` → tự chọn `format_id` bằng hàm `choose_format()` (xem `SYSTEM_DESIGN.md` §6) → truyền **format id tường minh** (ví dụ `"136+140"`).
- Ghép bằng `-c copy`, MP4 faststart; không postprocessor nặng (không embed thumbnail, không convert).

### 4.2 Tham số dùng khi **tải**
```python
def build_download_opts(job_dir: Path, fmt: str, merge_ext: str, hooks, settings, cookie_copy: Path | None) -> dict:
    opts = {
        "format": fmt,                          # ví dụ "136+140" hoặc "18"
        "outtmpl": str(job_dir / "%(id)s.%(ext)s"),
        "merge_output_format": merge_ext,       # "mp4" (mặc định) hoặc "mkv" (dự phòng non-H.264)
        "noplaylist": True,
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "logger": YtdlpLogger(),                # chuyển log vào job_logs
        "progress_hooks": [hooks.progress],
        "postprocessor_hooks": [hooks.postprocessor],
        # Chống chặn & chịu lỗi
        "sleep_interval": settings.ytdlp_sleep_min_sec,       # ngẫu nhiên trong [min, max]
        "max_sleep_interval": settings.ytdlp_sleep_max_sec,
        "sleep_interval_requests": 1,
        "retries": 5,
        "fragment_retries": 5,
        "extractor_retries": 2,
        "file_access_retries": 2,
        "socket_timeout": settings.ytdlp_socket_timeout_sec,
        # Tài nguyên
        "concurrent_fragment_downloads": 1,
        "max_filesize": settings.max_file_size_mb * 1024 * 1024,
        "ratelimit": parse_rate(settings.ytdlp_rate_limit),   # None nếu rỗng
        "check_formats": False,                 # tránh request thừa
        "writethumbnail": False,
        "writeinfojson": False,
        "writesubtitles": False,
        "overwrites": True,
        "continuedl": False,                    # tmp luôn sạch, không resume
        "geo_bypass": False,
        # Ghép luồng không re-encode, moov lên đầu để streaming
        "postprocessor_args": {"merger+ffmpeg_o": ["-c", "copy", "-movflags", "+faststart"]},
        "ffmpeg_location": "/usr/local/bin",    # thư mục chứa ffmpeg & ffprobe
    }
    if cookie_copy:
        opts["cookiefile"] = str(cookie_copy)   # bản sao tạm của data/cookies.txt
    opts["js_runtimes"] = {settings.js_runtime: ({"path": settings.js_runtime_path} if settings.js_runtime_path else {})}
    return opts
```
> `js_runtimes` là tùy chọn embedding tương ứng `--js-runtimes RUNTIME[:PATH]`. Nếu phiên bản yt-dlp cài được dùng tên khác, Agent kiểm tra bằng `python -c "import yt_dlp; help(yt_dlp.YoutubeDL)"` / `yt-dlp --help | grep -i js-runtimes` và chạy `yt-dlp -v <url>` để thấy dòng `JS Challenge Providers`. Deno mặc định bật nên có thể bỏ qua tham số khi `JS_RUNTIME=deno` và `deno` có trong `PATH`.

### 4.3 Tham số dùng khi **chỉ lấy metadata** (`extract_info(download=False)`)
Giống §4.2 nhưng: `"skip_download": True`, `"format": None` (lấy toàn bộ `formats`), không hook, thêm `"extract_flat": False`.

### 4.4 Tham số dùng khi **liệt kê playlist/channel**
```python
{
    "extract_flat": "in_playlist",   # tương đương --flat-playlist
    "skip_download": True,
    "quiet": True,
    "sleep_interval_requests": 1,
    "ignoreerrors": "only_download",
    "cookiefile": ...,               # nếu có
    "js_runtimes": {...},
}
```
Entry cần giữ lại: `id`, `title`, `duration`, `uploader`/`channel`, `url`. Lọc `ie_key == "Youtube"` và `id` khớp `^[A-Za-z0-9_-]{11}$`.

### 4.5 Quy tắc chọn stream (tóm tắt, chi tiết ở SYSTEM_DESIGN §6)
- Video: `vcodec` bắt đầu `avc1`, `acodec` là `none`, `height <= bậc`.
- Audio: `ext == 'm4a'`, `acodec` bắt đầu `mp4a`, `abr <= 160`; ưu tiên track ngôn ngữ gốc.
- Progressive (có cả hình+tiếng, `avc1`+`mp4a`) chỉ dùng khi không có video-only phù hợp.
- Dự phòng non-H.264 → `merge_output_format='mkv'`, `is_streamable=0`.

### 4.6 JS runtime
- Cài Deno vào image (`COPY --from=denoland/deno:bin-<phiên bản>`; kiểm tra tag tồn tại trên Docker Hub) và đảm bảo `deno` trong `PATH`.
- Deno chỉ chạy ngắn trong lúc trích xuất (mỗi video vài giây) rồi thoát; ước tính +60–150MB RSS tạm thời, nằm trong ngân sách 512MB.
- Phương án nhẹ: QuickJS/quickjs-ng (`JS_RUNTIME=quickjs`, `JS_RUNTIME_PATH=/usr/local/bin/qjs`).

## 5. Cấu hình ffmpeg/ffprobe

```bash
# ffprobe (một lần, JSON)
ffprobe -v error -select_streams v:0 \
  -show_entries stream=codec_name,width,height:format=duration,size \
  -of json /app/tmp/job_42/<ID>.mp4

# Thumbnail: seek TRƯỚC -i (nhanh), 1 khung hình, scale tối đa 320px
nice -n 19 ffmpeg -nostdin -y -loglevel error -ss <T> -i /app/tmp/job_42/<ID>.mp4 \
  -frames:v 1 -vf "scale='if(gt(iw,ih),min(320,iw),-2)':'if(gt(iw,ih),-2,min(320,ih))'" \
  -q:v 5 /app/tmp/job_42/thumb.jpg

# Ghép dự phòng (nếu cần tự ghép ngoài yt-dlp) — KHÔNG re-encode
nice -n 19 ffmpeg -nostdin -y -i video.mp4 -i audio.m4a -c copy -movflags +faststart out.mp4
```
- `T = 0` nếu `duration < 2`; còn lại `T = min(max(duration * 0.1, 1), 60)`.
- Nếu thumbnail > 200KB → tăng `-q:v` (6, 8) tối đa 2 lần.
- Mọi subprocess ffmpeg/ffprobe chạy qua `asyncio.create_subprocess_exec`, có timeout (probe 60s, thumbnail 60s), `stdin=DEVNULL`.

## 6. Cấu hình Telethon cụ thể

```python
from telethon import TelegramClient, errors
from telethon.tl.types import DocumentAttributeVideo, PeerChannel

client = TelegramClient(
    session=str(settings.data_dir / settings.tg_session_name),   # data/archiver_bot.session
    api_id=settings.tg_api_id,
    api_hash=settings.tg_api_hash,
    flood_sleep_threshold=0,       # TỰ xử lý FloodWait để hiển thị UI (không để Telethon ngủ ngầm)
    request_retries=3,
    connection_retries=5,
    retry_delay=2,
    auto_reconnect=True,
    timeout=20,
    receive_updates=False,         # bot chỉ upload; không nhận update → tiết kiệm RAM/băng thông
    device_model="yt-to-tg-archiver",
)
await client.start(bot_token=settings.tg_bot_token)
target = await client.get_entity(PeerChannel(abs_channel_id))     # abs_channel_id = TG_CHANNEL_ID bỏ tiền tố -100
```

```python
async def send_video(client, target, path, thumb, meta, caption, progress_cb):
    return await client.send_file(
        target,
        file=str(path),                    # đường dẫn → Telethon đọc từng part, KHÔNG nạp cả file vào RAM
        caption=caption,
        thumb=str(thumb) if thumb else None,
        supports_streaming=True,
        force_document=not meta.is_streamable,
        part_size_kb=512,
        attributes=[DocumentAttributeVideo(
            duration=int(meta.duration), w=meta.width, h=meta.height, supports_streaming=True
        )] if meta.is_streamable else None,
        progress_callback=progress_cb,     # (sent_bytes, total_bytes) — đồng bộ, throttle ở phía ngoài
    )
```

Xử lý lỗi:
| Ngoại lệ Telethon | Hành động |
|-------------------|-----------|
| `errors.FloodWaitError` (`.seconds`) | Ngủ `seconds + 2`, thử lại (tối đa `TG_MAX_FLOOD_RETRIES`) |
| `errors.SlowModeWaitError` | Như trên |
| `errors.ChatWriteForbiddenError`, `errors.ChannelPrivateError`, `errors.ChatAdminRequiredError`, `errors.UserBannedInChannelError` | `TELEGRAM_AUTH` + auto-pause |
| `errors.AuthKeyError`, `errors.AccessTokenInvalidError`, `errors.AccessTokenExpiredError` | `TELEGRAM_AUTH` + auto-pause |
| `errors.FilePartsInvalidError`, `errors.FilePartTooBigError`, `errors.FileTooBigError`(nếu có) | `FILE_TOO_LARGE` |
| `ConnectionError`, `TimeoutError`, `OSError`, `errors.RPCError` khác | Retry nội bộ 3 lần (5/15/45s) → `UPLOAD_FAILED` |
| `asyncio.CancelledError` | Dừng, dọn tmp, re-raise |

Ghi chú:
- `TG_CHANNEL_ID` dạng `-1001234567890`. `abs_channel_id = int(str(TG_CHANNEL_ID)[4:])`.
- Link tin nhắn: private → `https://t.me/c/<abs_channel_id>/<message_id>`; nếu có `TG_CHANNEL_USERNAME` → `https://t.me/<username>/<message_id>`.
- Giới hạn cứng Telegram qua MTProto ≈ 2000 MiB (4000 part × 512 KiB) cho bot. `MAX_FILE_SIZE_MB=1900` để dư an toàn.
- Nếu `get_entity` báo `Cannot find any entity`: đảm bảo bot đã là **admin** channel; thử đăng một tin nhắn bất kỳ trong channel rồi chạy lại `python -m app.cli verify-telegram`.
- Khi khởi động kiểm tra `cryptg` đã hoạt động: `from telethon.crypto import AES; AES.__module__`… nếu không import được `cryptg` → log `WARNING` và `/api/system.cryptg=false`.

## 7. Giới hạn tài nguyên (tóm tắt)

| Cơ chế | Giá trị |
|--------|---------|
| Docker | `cpus: "0.6"`, `mem_limit: 512m`, `memswap_limit: 768m`, `pids_limit: 200`, `init: true` |
| Ưu tiên | `nice -n 19 ionice -c 3` bọc lệnh khởi chạy |
| Thread | executor yt-dlp `max_workers=1`, executor extraction `max_workers=1` |
| SQLite | `cache_size=-2000`, `journal_mode=WAL`, `temp_store=MEMORY`, `mmap_size=0` |
| SSE | tối đa 5 client, queue 200 sự kiện/client |
