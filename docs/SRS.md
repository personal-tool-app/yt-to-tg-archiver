# SRS — Đặc tả yêu cầu phần mềm

Phiên bản: 1.0 · Phạm vi: MVP · Từ khóa **PHẢI / KHÔNG ĐƯỢC / NÊN** theo nghĩa RFC 2119.

## 1. Tổng quan hệ thống

Một tiến trình Python duy nhất gồm: **FastAPI** (REST + SSE + HTML), **Worker asyncio** (1 job tại một thời điểm), **SQLite** (`data/archiver.db`), gọi **yt-dlp** (thread riêng), **ffmpeg/ffprobe** (subprocess), **Telethon** (MTProto, bot token).

## 2. Yêu cầu chức năng (FR)

### 2.1 Nhập liệu
| ID | Yêu cầu |
|----|---------|
| FR-01 | `POST /api/jobs/enqueue` PHẢI nhận `input` nhiều dòng; mỗi dòng được phân loại: `video` / `playlist` / `channel` / `invalid`. Chấp nhận thêm ID trần 11 ký tự. Giới hạn `MAX_ENQUEUE_LINES=5000`, body ≤ 1MB |
| FR-02 | URL channel/playlist PHẢI tạo 1 bản ghi `sources` (`status='resolving'`) và trích xuất nền bằng `yt-dlp extract_flat='in_playlist'`; không tải video. Với channel, chuẩn hóa sang các tab trong `channel_tabs` (mặc định `videos`,`shorts`,`streams`); tab không tồn tại bị bỏ qua (log `warn`). Mỗi video tìm thấy đi qua FR-03/04 |
| FR-03 | Chuẩn hóa URL video: nhận `youtube.com/watch?v=`, `youtu.be/`, `/shorts/`, `/live/`, `/embed/`, `m.youtube.com`, `music.youtube.com/watch`. Bỏ `list`, `t`, `index`, `si`, `pp`. `url` lưu dạng `https://www.youtube.com/watch?v=<ID>`. `watch?v=X&list=Y` → coi là video đơn (X) |
| FR-04 | Chống trùng theo `youtube_video_id` (ràng buộc `UNIQUE`). Dùng `INSERT ... ON CONFLICT DO NOTHING`; thống kê `added/duplicates`; trả `existing[]` kèm `job_id`, `status` |
| FR-05 | Với `video` thêm trực tiếp, KHÔNG gọi mạng lúc enqueue (phản hồi tức thì). `title`, `duration_sec`... được điền khi worker xử lý job |
| FR-06 | Với video lấy từ playlist/channel, `title`, `duration_sec`, `channel_title` lấy từ flat extraction nếu có |

### 2.2 Hàng đợi & vòng đời
| ID | Yêu cầu |
|----|---------|
| FR-07 | Trạng thái job chỉ gồm: `pending`, `downloading`, `uploading`, `done`, `failed` (xem state machine ở `SYSTEM_DESIGN.md`) |
| FR-08 | Worker PHẢI chọn job: `status='pending' AND (next_attempt_at IS NULL OR next_attempt_at <= now) ORDER BY priority DESC, id ASC LIMIT 1` và claim nguyên tử bằng `UPDATE ... WHERE id=? AND status='pending'` |
| FR-09 | Concurrency = 1: không bao giờ có >1 job ở `downloading`/`uploading` |
| FR-10 | `GET /api/jobs` hỗ trợ `status`, `q` (tiêu đề/ID), `source_id`, `limit` (mặc định 50, tối đa 200), `offset`, `sort` |
| FR-11 | `GET /api/stats` trả tổng và đếm theo trạng thái, tổng dung lượng/thời lượng đã lưu |
| FR-12 | Pause/Resume worker, bền qua restart (`app_state.worker_paused`). Pause là **graceful**: job đang chạy hoàn tất rồi mới dừng |
| FR-13 | Retry 1 job / tất cả job `failed`: đặt `pending`, `attempts=0`, xóa lỗi, `next_attempt_at=NULL` |
| FR-14 | Cancel job đang `downloading`/`uploading`; Xóa job (`DELETE`) bị từ chối `409 JOB_ACTIVE` nếu job đang active; xóa hàng loạt theo trạng thái `done`/`failed`/`pending` |

### 2.3 Giám sát
| ID | Yêu cầu |
|----|---------|
| FR-15 | Tiến độ realtime qua SSE `progress`, tối đa 1 event/giây/job (throttle), gồm `percent`, `bytes_done`, `bytes_total`, `speed_bps`, `eta_sec` |
| FR-16 | Event `system` mỗi 5 giây: disk free/total, dung lượng `tmp/`, RSS của app, load average |
| FR-17 | Job `done` PHẢI lưu `telegram_chat_id`, `telegram_message_id`, `telegram_link`, `file_size_bytes`, `selected_height`, `finished_at` |
| FR-18 | Mỗi bước quan trọng ghi `job_logs` (`info/warn/error`); giữ tối đa 200 dòng/job, xóa log > 30 ngày khi khởi động |
| FR-19 | SSE: tối đa `SSE_MAX_CLIENTS=5` kết nối; heartbeat comment `: ping` mỗi 15 giây; kết nối mới nhận ngay `hello` (snapshot) |

### 2.4 Bảo mật & cấu hình
| ID | Yêu cầu |
|----|---------|
| FR-20 | Đăng nhập session cookie (`HttpOnly`, `SameSite=Strict`, `Secure` khi `COOKIE_SECURE=true`). Mật khẩu so khớp với `ADMIN_PASSWORD_HASH` (scrypt). Giới hạn đăng nhập sai 5 lần/15 phút/IP → `429`. Mọi request thay đổi trạng thái kiểm tra header `Origin`/`Host` (chống CSRF) |
| FR-21 | `PUT /api/settings/cookies` nhận `multipart/form-data` (`file`), kiểm tra định dạng Netscape, lưu `data/cookies.txt` với quyền `0600`. `GET` trả trạng thái (không trả nội dung). `DELETE` xóa file |
| FR-22 | `GET /healthz` không cần auth, chỉ trả `{"status":"ok"}`; KHÔNG lộ thông tin hệ thống |

### 2.5 Tải & xử lý media
| ID | Yêu cầu |
|----|---------|
| FR-23 | Trước khi tải PHẢI gọi `extract_info(download=False)` để lấy `formats`, `duration`, `is_live`, `availability`. Từ chối livestream đang phát/premiere chưa chiếu (`LIVE_NOT_ARCHIVABLE`) |
| FR-24 | **Chọn format theo bậc thang** (`RESOLUTION_LADDER`, mặc định `720,480,360,240`): ở mỗi bậc chọn video `avc1` cao nhất ≤ bậc + audio `m4a` (`mp4a`) tốt nhất (abr ≤ 160); ước lượng `est = size_video + size_audio`. Chọn bậc đầu tiên thỏa `est <= MAX_FILE_SIZE_MB` **và** `est*2.1 + DISK_SAFETY_MB <= free_disk`. Không bậc nào thỏa → `FILE_TOO_LARGE` hoặc `INSUFFICIENT_DISK` (tùy nguyên nhân) mà **không tải** |
| FR-25 | Dự phòng: nếu không có stream `avc1` nào ≤ 480p → chọn video tốt nhất ≤ 480p bất kỳ codec + audio tốt nhất, merge sang `mkv` (`-c copy`), đặt `is_streamable=0`, upload dạng `document` (`force_document=True`) |
| FR-26 | Tuyệt đối KHÔNG re-encode. Ghép bằng `-c copy -movflags +faststart` (MP4). Cấm `-c:v libx264`, `-vf` (ngoại trừ lệnh tạo thumbnail) |
| FR-27 | Guard kích thước khi tải: `max_filesize` của yt-dlp = `MAX_FILE_SIZE_MB`; hook tiến độ hủy nếu `bytes_done` tổng > `MAX_FILE_SIZE_MB`; hủy nếu free disk < `DISK_HARD_STOP_MB` |
| FR-28 | `ffprobe` PHẢI lấy `duration`, `width`, `height`, `codec_name`; tạo thumbnail JPEG ≤ 320px cạnh dài, ≤ 200KB bằng 1 lần `ffmpeg -ss` (seek trước input) |
| FR-29 | Upload dạng `video` với `supports_streaming=True`, `DocumentAttributeVideo(duration, w, h, supports_streaming=True)`, `thumb=<jpg>`, truyền **đường dẫn file** (không đọc vào RAM), `part_size_kb=512`. Caption theo mẫu ở §5 |

### 2.6 Chịu lỗi & tự phục hồi
| ID | Yêu cầu |
|----|---------|
| FR-30 | Khi khởi động: job `downloading`/`uploading` → `pending` (KHÔNG tăng `attempts`, ghi log `warn`), xóa sạch `tmp/*`, kiểm tra `PRAGMA quick_check` |
| FR-31 | Bắt `FloodWaitError`: set `phase_detail='flood_wait'`, `wait_until`, ngủ `seconds + 2` (có thể bị cancel/pause-aware), thử lại cùng file; tối đa `TG_MAX_FLOOD_RETRIES=5` |
| FR-32 | Lỗi mạng khi upload (`ConnectionError`, `TimeoutError`, `OSError`): retry nội bộ 3 lần, chờ 5s/15s/45s; sau đó tính 1 attempt thất bại của job |
| FR-33 | Phân loại lỗi (bảng §4) → **retryable**: về `pending` với `next_attempt_at = now + min(RETRY_BACKOFF_BASE_SEC * 2^(attempts-1), RETRY_BACKOFF_MAX_SEC)`; hết `JOB_MAX_ATTEMPTS` → `failed`. **non-retryable**: `failed` ngay |
| FR-34 | Circuit breaker: `YT_BLOCK_THRESHOLD=3` job liên tiếp lỗi `BOT_DETECTED`/`IP_BLOCKED` → auto-pause `YOUTUBE_BLOCKED`. Một job tải thành công đặt lại bộ đếm |
| FR-35 | Auto-pause `LOW_DISK` khi free disk < `MIN_FREE_DISK_MB` trước khi claim job; `TELEGRAM_AUTH` khi `AuthKeyError`/`ChatWriteForbiddenError`/`ChannelPrivateError`/token sai; `COOKIES_EXPIRED` khi phát hiện cookies hết hạn |
| FR-36 | Cooldown ngẫu nhiên `JOB_COOLDOWN_MIN_SEC..MAX_SEC` giữa 2 job; yt-dlp dùng `sleep_interval=YTDLP_SLEEP_MIN_SEC`, `max_sleep_interval=YTDLP_SLEEP_MAX_SEC` |
| FR-37 | `finally` của mỗi job PHẢI xóa `tmp/job_<id>/` và cập nhật DB. Shutdown (SIGTERM) PHẢI hủy job hiện tại an toàn: về `pending`, xóa tmp, đóng Telethon, flush SQLite |

## 3. Yêu cầu phi chức năng (NFR)

### 3.1 Hiệu năng & tài nguyên
| ID | Chỉ tiêu | Cách đo |
|----|----------|---------|
| NFR-01 | RSS tiến trình app idle ≤ **150MB**, khi đang xử lý ≤ **300MB**, đỉnh ≤ **450MB** (lúc yt-dlp + JS runtime) | `/api/system.rss_bytes`, `docker stats` |
| NFR-02 | Container `mem_limit=512m`, `memswap_limit=768m`; không kích hoạt OOM-kill trong test 5 video | `docker inspect` `OOMKilled=false` |
| NFR-03 | CPU container trung bình ≤ 60% 1 core (`cpus: 0.6`); tiến trình chạy `nice 19`, `ionice -c3` | `docker stats`, `ps -o ni` |
| NFR-04 | Đỉnh dùng ổ cứng ≈ `2.1 × est_size`; sau job trả về mức ban đầu (± 50MB) | `df`, `du tmp/` |
| NFR-05 | KHÔNG nạp cả file vào RAM: không `read()` file video, không `bytes` buffer > 8MB | review code, test RSS |
| NFR-06 | Chỉ 1 uvicorn worker, 1 event loop, 1 thread pool cho yt-dlp (`max_workers=1`) + 1 thread cho extraction | review |
| NFR-07 | Log ra stdout, xoay vòng bởi Docker (`max-size 10m × 3`); không ghi log file nội bộ | compose |
| NFR-08 | SQLite WAL, `synchronous=NORMAL`, `cache_size=-2000` (~2MB), progress chỉ flush DB mỗi `DB_PROGRESS_FLUSH_SEC=5` | review |
| NFR-09 | API p95 < 200ms cho `GET /api/jobs` với 10.000 job | benchmark đơn giản |

### 3.2 Bảo mật
| ID | Yêu cầu |
|----|---------|
| NFR-10 | Bind `127.0.0.1` ở host; truy cập ngoài qua reverse proxy HTTPS |
| NFR-11 | Secret chỉ trong `.env` (quyền `0600`), không log `TG_BOT_TOKEN`, `TG_API_HASH`, `SESSION_SECRET`, nội dung cookies |
| NFR-12 | Mật khẩu hash scrypt (`N=2^14, r=8, p=1`), so sánh `hmac.compare_digest` |
| NFR-13 | Cookies lưu `0600`, không bao giờ trả nội dung qua API; log chỉ ghi số lượng |
| NFR-14 | Container chạy user không phải root (UID 1000), `read_only` không bắt buộc nhưng `no-new-privileges: true` |
| NFR-15 | Không SSRF: chỉ chấp nhận host `youtube.com`, `www.youtube.com`, `m.youtube.com`, `music.youtube.com`, `youtu.be` |
| NFR-16 | Jinja2 autoescape bật; tiêu đề video luôn được escape; không dùng `|safe` với dữ liệu ngoài |

### 3.3 Độ tin cậy
| ID | Yêu cầu |
|----|---------|
| NFR-17 | Mất điện/restart bất kỳ lúc nào không làm hỏng DB (WAL) và không để job kẹt (FR-30) |
| NFR-18 | Mọi thao tác ghi DB nhiều bước chạy trong transaction |
| NFR-19 | Docker `restart: unless-stopped`, `stop_grace_period: 60s`, healthcheck `/healthz` mỗi 30s |
| NFR-20 | Backup `archiver.db` bằng `sqlite3 .backup` (script `scripts/backup_db.sh`) |

### 3.4 Khả năng bảo trì
| ID | Yêu cầu |
|----|---------|
| NFR-21 | Type hints đầy đủ, `ruff` sạch, test ≥ 70% module `urls`, `errors`, `repo`, format selection |
| NFR-22 | Mọi tham số điều chỉnh qua biến môi trường (không hard-code) |
| NFR-23 | Giao diện không cần build step; JS tự viết ≤ 300 dòng |
| NFR-24 | Giao diện tuân thủ `UI_DESIGN_RULES.md`: câu chữ tiếng Việt thân thiện từ `app/ui_copy.py` (đủ 18 mã lỗi, 5 lý do tạm dừng, 5 trạng thái job, 5 trạng thái worker), không emoji/gradient/kính mờ/chữ IN HOA, chữ ≥ 14px, tương phản ≥ 4,5:1, dùng được bằng bàn phím; kiểm bằng `tests/unit/test_ui_copy.py` và `test_ui_rules.py` |

## 4. Bảng mã lỗi (`error_code`) — nguồn sự thật

`retry` = hệ thống tự retry (backoff). `pause` = kích hoạt auto-pause. Khớp theo *chuỗi con (không phân biệt hoa thường)* trong message của yt-dlp.

| `error_code` | Nhận diện | Retry tự động | Auto-pause | Gợi ý cho Admin |
|--------------|-----------|---------------|------------|-----------------|
| `VIDEO_UNAVAILABLE` | `Private video`, `Video unavailable`, `has been removed`, `account associated with this video has been terminated`, `This video is not available` | Không | — | Bỏ qua/xóa job |
| `AGE_RESTRICTED` | `Sign in to confirm your age`, `age-restricted` | Không (nếu đã có cookies) | — | Cập nhật cookies tài khoản đã xác minh tuổi |
| `MEMBERS_ONLY` | `Join this channel`, `members-only` | Không | — | Cần cookies của tài khoản là thành viên |
| `GEO_BLOCKED` | `not available in your country`, `blocked it in your country` | Không | — | Dùng VPS khác vùng |
| `LIVE_NOT_ARCHIVABLE` | `is_live=true`, `Premieres in`, `live event will begin` | Có (chờ) | — | Thử lại sau khi live kết thúc |
| `BOT_DETECTED` | `Sign in to confirm you` + `not a bot` | Có | Sau `YT_BLOCK_THRESHOLD` liên tiếp → `YOUTUBE_BLOCKED` | Cập nhật cookies, chờ |
| `IP_BLOCKED` | `HTTP Error 429`, `Too Many Requests`, `HTTP Error 403` (sau retry nội bộ) | Có | như trên | Giảm tốc độ, chờ, đổi IP |
| `COOKIES_EXPIRED` | `cookies are no longer valid`, `account cookies` + `rotated` | Không | `COOKIES_EXPIRED` | Xuất lại cookies |
| `NO_COMPATIBLE_FORMAT` | `Requested format is not available`, không có format phù hợp | Có (1 lần) | — | Cập nhật yt-dlp / JS runtime |
| `FILE_TOO_LARGE` | `est > MAX_FILE_SIZE_MB` ở mọi bậc, hoặc vượt khi đang tải | Không | — | Chờ tính năng tách file (ngoài MVP) |
| `INSUFFICIENT_DISK` | Không đủ ổ ở mọi bậc / free < `DISK_HARD_STOP_MB` khi tải | Có | — | Giải phóng ổ cứng |
| `DOWNLOAD_FAILED` | Lỗi tải khác (mạng, timeout) | Có | — | Xem log |
| `MERGE_FAILED` | `ffmpeg` trả mã ≠ 0 khi ghép | Có | — | Xem log; kiểm tra ffmpeg |
| `PROBE_FAILED` | `ffprobe` lỗi/file hỏng | Có | — | |
| `UPLOAD_FAILED` | Lỗi Telethon khác sau retry | Có | — | |
| `TELEGRAM_AUTH` | Token sai, bot không phải admin, channel không tồn tại/riêng tư không truy cập | Không | `TELEGRAM_AUTH` | Sửa `.env`, thêm bot làm admin |
| `CANCELLED` | Admin bấm Cancel | Không | — | Retry nếu muốn |
| `UNKNOWN` | Ngoại lệ không phân loại | Có | — | Xem log |

## 5. Quy ước caption Telegram

```
{title}

📅 {upload_date}   📺 {channel_title}
🔗 https://www.youtube.com/watch?v={youtube_video_id}
#yt_{youtube_video_id}
```
- Giới hạn caption 1024 ký tự (`CAPTION_MAX_LEN=1024`); cắt `title` bằng `…` để vừa.
- `upload_date` dạng `YYYY-MM-DD` (từ `YYYYMMDD` của yt-dlp). Thiếu trường → bỏ dòng tương ứng.
- Hashtag `#yt_<ID>` dùng để tìm kiếm chính xác trong Telegram.
- Không dùng `parse_mode` (văn bản thuần) để tránh lỗi ký tự đặc biệt trong tiêu đề.

## 6. Edge cases (EC) và hành vi bắt buộc

| ID | Tình huống | Hành vi |
|----|-----------|---------|
| EC-01 | **YouTube chặn IP / bot-check** | Phân loại `BOT_DETECTED`/`IP_BLOCKED` → `pending` + backoff (60s, 120s, 240s…). 3 job liên tiếp → auto-pause `YOUTUBE_BLOCKED`, banner UI. Khuyến nghị cập nhật cookies + tăng `YTDLP_SLEEP_*` |
| EC-02 | **Video > 2GB** | Ước lượng trước khi tải; hạ bậc 720→480→360→240. Nếu vẫn lớn → `FILE_TOO_LARGE`, không tải. Nếu không có size ước lượng, đặt `max_filesize` + hook hủy giữa chừng; xóa tmp |
| EC-03 | **FloodWait Telegram** | Sleep `seconds+2`, hiển thị đếm ngược, thử lại tối đa 5 lần; vượt → `UPLOAD_FAILED` (retryable) |
| EC-04 | **Restart VPS giữa chừng** | FR-30: về `pending`, dọn tmp, tiếp tục. Telegram có thể đã nhận một phần: upload dở KHÔNG tạo tin nhắn, an toàn upload lại. **Trường hợp hiếm**: tin nhắn đã gửi nhưng DB chưa kịp ghi `done` → có thể trùng 1 video; chấp nhận, tìm bằng `#yt_<ID>` |
| EC-05 | **Cookies hết hạn** | Nếu yt-dlp báo cookies không hợp lệ → `COOKIES_EXPIRED` + auto-pause. UI banner hướng dẫn xuất lại; Resume sau khi cập nhật |
| EC-06 | Ổ cứng gần đầy từ app khác | Trước claim: free < `MIN_FREE_DISK_MB` → auto-pause `LOW_DISK`. Giữa lúc tải: free < `DISK_HARD_STOP_MB` → hủy job, xóa tmp, `INSUFFICIENT_DISK` |
| EC-07 | Video private/đã xóa/members-only | `failed` ngay theo bảng §4 |
| EC-08 | Livestream đang phát / premiere | `LIVE_NOT_ARCHIVABLE` (retry với backoff dài) |
| EC-09 | Playlist/channel chứa video trùng hoặc đã có | Dedup, chỉ thêm video mới |
| EC-10 | Channel có hàng nghìn video | Extraction chạy nền, chèn theo lô 200/transaction, SSE `source_update` mỗi lô |
| EC-11 | Người dùng thêm cùng lúc 2 lần cùng URL | `UNIQUE` + `ON CONFLICT DO NOTHING` đảm bảo không trùng |
| EC-12 | Mất mạng giữa lúc tải | yt-dlp retry nội bộ (`retries=5`); lỗi cuối → `DOWNLOAD_FAILED` retry backoff |
| EC-13 | Tiêu đề chứa emoji, ký tự RTL, HTML | Lưu nguyên văn UTF-8; template escape; tên file tạm chỉ dùng `<ID>` (không dùng title) |
| EC-14 | `MAX_FILE_SIZE_MB` > thực tế Telegram | Validate cấu hình: `MAX_FILE_SIZE_MB <= 1950`, quá thì từ chối khởi động |
| EC-15 | Admin pause rồi restart | Giữ `paused` (trạng thái bền) |
| EC-16 | Bot Telegram chưa có quyền đăng bài | `ChatWriteForbiddenError` → `TELEGRAM_AUTH` + auto-pause |
| EC-17 | Hai yêu cầu Resume/Pause đồng thời | Thao tác idempotent, ghi `app_state` trong transaction |
| EC-18 | yt-dlp trả file khác đuôi dự kiến (`.mkv`, `.webm`) | Tìm file kết quả bằng `glob(tmp/job_<id>/<ID>.*)`, loại `.part`, `.ytdl`, `.jpg` |
| EC-19 | JS runtime thiếu/không chạy | Log cảnh báo khi khởi động (`/api/system.js_runtime`), job lỗi `NO_COMPATIBLE_FORMAT` kèm hướng dẫn trong log |
| EC-20 | `cryptg` không cài được | Cảnh báo; upload chạy chậm và dùng CPU cao. `/api/system.cryptg=false` |

## 7. Giới hạn đã biết
- Một số video chỉ có `vp9`/`av1` ở độ phân giải cao: dùng bậc thang + FR-25.
- Tốc độ upload tuần tự (Telethon, 1 kết nối) khoảng 2–10 MB/s tùy mạng; không thương lượng song song hóa vì giới hạn CPU/RAM.
- Việc tuân thủ ToS của YouTube/Telegram thuộc trách nhiệm người dùng.
