# DATABASE_AND_API — Schema, REST API, SSE, UI

> File này là **nguồn sự thật** cho tên bảng/cột/endpoint/payload. Mọi file khác phải khớp.

## 1. Quy ước dữ liệu

- Thời gian: `TEXT` ISO-8601 UTC, định dạng `YYYY-MM-DDTHH:MM:SS.mmmZ` (`strftime('%Y-%m-%dT%H:%M:%fZ','now')`). So sánh chuỗi = so sánh thời gian.
- Boolean: `INTEGER` 0/1. Kích thước: `INTEGER` byte. Tốc độ: byte/giây.
- `upload_date`: `YYYY-MM-DD`.
- Khóa chính tự tăng `INTEGER PRIMARY KEY AUTOINCREMENT`.
- Migration bằng `PRAGMA user_version` (hiện tại **1**).

### PRAGMA mỗi kết nối
```sql
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;
PRAGMA busy_timeout = 5000;
PRAGMA cache_size = -2000;     -- ~2MB
PRAGMA temp_store = MEMORY;
PRAGMA mmap_size = 0;
```

## 2. Schema SQLite (migration v1)

```sql
-- ============ sources: một lần người dùng thêm channel/playlist/danh sách ============
CREATE TABLE IF NOT EXISTS sources (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  kind           TEXT    NOT NULL CHECK (kind IN ('video_list','channel','playlist')),
  input_url      TEXT    NOT NULL,                       -- 'video_list': dòng đầu + " (+N)"; cắt ≤ 500 ký tự
  title          TEXT,                                   -- tên channel/playlist khi biết
  status         TEXT    NOT NULL DEFAULT 'resolving'
                 CHECK (status IN ('resolving','ready','failed')),
  total_found    INTEGER NOT NULL DEFAULT 0,             -- số video tìm thấy
  added          INTEGER NOT NULL DEFAULT 0,             -- số job mới tạo
  duplicates     INTEGER NOT NULL DEFAULT 0,
  invalid        INTEGER NOT NULL DEFAULT 0,
  error_message  TEXT,
  created_at     TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  finished_at    TEXT
);

-- ============ jobs: mỗi video là một job ============
CREATE TABLE IF NOT EXISTS jobs (
  id                    INTEGER PRIMARY KEY AUTOINCREMENT,
  youtube_video_id      TEXT    NOT NULL UNIQUE
                        CHECK (length(youtube_video_id) = 11),
  url                   TEXT    NOT NULL,                -- https://www.youtube.com/watch?v=<ID>
  source_id             INTEGER REFERENCES sources(id) ON DELETE SET NULL,

  -- metadata video
  title                 TEXT,
  channel_title         TEXT,
  upload_date           TEXT,                            -- YYYY-MM-DD
  duration_sec          INTEGER,
  width                 INTEGER,
  height                INTEGER,

  -- vòng đời
  status                TEXT    NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('pending','downloading','uploading','done','failed')),
  priority              INTEGER NOT NULL DEFAULT 0,      -- lớn hơn = làm trước
  attempts              INTEGER NOT NULL DEFAULT 0,
  max_attempts          INTEGER NOT NULL DEFAULT 3,
  next_attempt_at       TEXT,                            -- NULL = làm ngay; dùng cho backoff
  phase_detail          TEXT
                        CHECK (phase_detail IS NULL OR phase_detail IN
                          ('extracting','merging','probing','thumbnail','flood_wait')),
  wait_until            TEXT,                            -- khi phase_detail='flood_wait'

  -- tiến độ (chỉ flush mỗi DB_PROGRESS_FLUSH_SEC giây)
  progress_percent      REAL    NOT NULL DEFAULT 0 CHECK (progress_percent >= 0 AND progress_percent <= 100),
  speed_bps             INTEGER,
  eta_sec               INTEGER,

  -- định dạng đã chọn
  selected_format       TEXT,                            -- vd '136+140'
  selected_height       INTEGER,
  estimated_size_bytes  INTEGER,
  file_size_bytes       INTEGER,
  is_streamable         INTEGER NOT NULL DEFAULT 1 CHECK (is_streamable IN (0,1)),

  -- lỗi
  error_code            TEXT,                            -- xem SRS.md §4
  error_message         TEXT,                            -- ≤ 1000 ký tự

  -- kết quả Telegram
  telegram_chat_id      INTEGER,                         -- vd -1001234567890
  telegram_message_id   INTEGER,
  telegram_link         TEXT,

  created_at            TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  updated_at            TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  started_at            TEXT,                            -- lần claim gần nhất
  finished_at           TEXT                             -- done hoặc failed
);

CREATE INDEX IF NOT EXISTS idx_jobs_status_id   ON jobs(status, id);
CREATE INDEX IF NOT EXISTS idx_jobs_pending_q   ON jobs(priority DESC, id ASC) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS idx_jobs_source      ON jobs(source_id);
CREATE INDEX IF NOT EXISTS idx_jobs_done_time   ON jobs(finished_at DESC) WHERE status = 'done';
CREATE INDEX IF NOT EXISTS idx_jobs_updated     ON jobs(updated_at DESC);

CREATE TRIGGER IF NOT EXISTS trg_jobs_touch
AFTER UPDATE ON jobs
FOR EACH ROW WHEN NEW.updated_at = OLD.updated_at
BEGIN
  UPDATE jobs SET updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = NEW.id;
END;

-- ============ job_logs: nhật ký theo job ============
CREATE TABLE IF NOT EXISTS job_logs (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id      INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
  level       TEXT    NOT NULL CHECK (level IN ('info','warn','error')),
  message     TEXT    NOT NULL,                          -- ≤ 2000 ký tự
  created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS idx_job_logs_job ON job_logs(job_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_job_logs_time ON job_logs(created_at);

-- ============ app_state: key-value bền vững ============
CREATE TABLE IF NOT EXISTS app_state (
  key         TEXT PRIMARY KEY,
  value       TEXT NOT NULL,
  updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
-- Khóa dùng:
--   worker_paused   '0' | '1'
--   pause_reason    '' | USER | LOW_DISK | YOUTUBE_BLOCKED | COOKIES_EXPIRED | TELEGRAM_AUTH
--   cookies_updated_at  ISO time
INSERT OR IGNORE INTO app_state(key, value) VALUES ('worker_paused','0'), ('pause_reason','');

PRAGMA user_version = 1;
```

### Truy vấn then chốt (đặt trong `repo.py`)

```sql
-- Chọn job kế tiếp (chỉ khi không có job active)
SELECT id FROM jobs
WHERE status = 'pending' AND (next_attempt_at IS NULL OR next_attempt_at <= :now)
ORDER BY priority DESC, id ASC LIMIT 1;

-- Claim nguyên tử (rowcount = 1 mới thành công)
UPDATE jobs SET status='downloading', attempts = attempts + 1, started_at = :now,
       phase_detail='extracting', progress_percent=0, speed_bps=NULL, eta_sec=NULL,
       error_code=NULL, error_message=NULL, next_attempt_at=NULL
WHERE id = :id AND status = 'pending';

-- Thống kê
SELECT status, COUNT(*) AS n FROM jobs GROUP BY status;
SELECT COALESCE(SUM(file_size_bytes),0) AS bytes, COALESCE(SUM(duration_sec),0) AS secs
FROM jobs WHERE status='done';

-- Tìm kiếm (q): ID chính xác hoặc LIKE tiêu đề (escape % _ \)
SELECT * FROM jobs
WHERE (:status IS NULL OR status = :status)
  AND (:q IS NULL OR youtube_video_id = :q OR title LIKE '%' || :q_escaped || '%' ESCAPE '\')
ORDER BY ... LIMIT :limit OFFSET :offset;

-- Chèn chống trùng
INSERT INTO jobs (youtube_video_id, url, source_id, title, channel_title, duration_sec, priority)
VALUES (...) ON CONFLICT(youtube_video_id) DO NOTHING;     -- rowcount 0 = trùng
```

Sắp xếp `sort=queue` (mặc định):
```sql
ORDER BY CASE status WHEN 'downloading' THEN 0 WHEN 'uploading' THEN 1 WHEN 'pending' THEN 2
                     WHEN 'failed' THEN 3 ELSE 4 END,
         CASE WHEN status='done' THEN NULL ELSE priority END DESC,
         CASE WHEN status='done' THEN finished_at END DESC,
         id ASC
```
Các `sort` khác: `id_asc`, `id_desc`, `updated_desc`.

## 3. Quy ước REST API

- Base: `/api`. Auth: cookie session (đăng nhập qua `/login`). Chưa đăng nhập → `401` JSON `{"error":{"code":"UNAUTHORIZED",...}}` (trang HTML thì redirect `303 /login`).
- Request/response JSON UTF-8, trừ upload cookies (`multipart/form-data`).
- Mọi `POST/PUT/DELETE`: server kiểm tra `Origin` (nếu có) khớp `Host`, sai → `403 CSRF_ORIGIN_MISMATCH`.
- Lỗi chuẩn:
```json
{ "error": { "code": "JOB_ACTIVE", "message": "Job đang xử lý, hãy Cancel trước khi xóa." } }
```
| HTTP | Dùng khi |
|------|----------|
| 200 | OK |
| 202 | Chấp nhận, xử lý nền (enqueue) |
| 204 | Không nội dung (DELETE thành công) |
| 400 | Tham số sai |
| 401 | Chưa đăng nhập |
| 403 | CSRF |
| 404 | Không thấy tài nguyên |
| 409 | Xung đột trạng thái (`JOB_ACTIVE`, `INVALID_TRANSITION`, `LOW_DISK`) |
| 413 | Body quá lớn |
| 422 | Dữ liệu sai nghiệp vụ (`NO_VALID_URL`, `COOKIES_INVALID`) |
| 429 | Quá nhiều lần đăng nhập sai |
| 503 | Quá số SSE client |

## 4. Danh sách endpoint

### 4.1 Trang & xác thực
| Method | Path | Auth | Mô tả |
|--------|------|------|-------|
| GET | `/healthz` | Không | `{"status":"ok"}` (healthcheck Docker) |
| GET | `/login` | Không | Trang đăng nhập |
| POST | `/login` | Không | Form `username`, `password` → `303 /` + cookie; sai → trang login + lỗi (429 nếu bị khóa) |
| POST | `/logout` | Có | Xóa session → `303 /login` |
| GET | `/` | Có | Dashboard (Jinja) |

### 4.2 Partial HTML cho HTMX (chỉ GET)
| Method | Path | Mô tả |
|--------|------|-------|
| GET | `/ui/jobs` | `partials/jobs_table.html` — tham số như `GET /api/jobs` |
| GET | `/ui/stats` | `partials/stats.html` |
| GET | `/ui/jobs/{id}` | `partials/job_detail.html` (modal chi tiết + logs) |

### 4.3 Jobs & Sources
| Method | Path | Mô tả |
|--------|------|-------|
| POST | `/api/jobs/enqueue` | Thêm URL/channel/playlist (202) |
| GET | `/api/jobs` | Danh sách + lọc + phân trang |
| GET | `/api/jobs/{id}` | Chi tiết + 50 log gần nhất |
| POST | `/api/jobs/{id}/retry` | `failed` → `pending` |
| POST | `/api/jobs/retry-failed` | Retry mọi job `failed` |
| POST | `/api/jobs/{id}/cancel` | Hủy job đang `downloading`/`uploading` |
| DELETE | `/api/jobs/{id}` | Xóa job (409 nếu active) |
| DELETE | `/api/jobs?status=done\|failed\|pending` | Xóa hàng loạt (không cho phép status active; bắt buộc có `status`) |
| GET | `/api/sources/{id}` | Trạng thái 1 source |
| GET | `/api/stats` | Thống kê tổng quan |

### 4.4 Worker & hệ thống
| Method | Path | Mô tả |
|--------|------|-------|
| GET | `/api/worker` | Trạng thái worker |
| POST | `/api/worker/pause` | Pause graceful |
| POST | `/api/worker/resume` | Resume (409 `LOW_DISK` nếu ổ còn dưới ngưỡng) |
| GET | `/api/system` | Disk, RAM, load, JS runtime, cryptg, yt-dlp version |

### 4.5 Settings (cookies)
| Method | Path | Mô tả |
|--------|------|-------|
| GET | `/api/settings/cookies` | Trạng thái cookies |
| PUT | `/api/settings/cookies` | Upload `file` (multipart) |
| DELETE | `/api/settings/cookies` | Xóa cookies |

### 4.6 Realtime
| Method | Path | Mô tả |
|--------|------|-------|
| GET | `/api/events` | SSE (`text/event-stream`) |

## 5. Payload mẫu

### 5.1 `POST /api/jobs/enqueue`
Request:
```json
{
  "input": "https://youtu.be/dQw4w9WgXcQ?t=10\nhttps://www.youtube.com/watch?v=abcdefghijk&list=PLxyz\nhttps://www.youtube.com/@mychannel\nlinh tinh",
  "channel_tabs": ["videos", "shorts", "streams"],
  "priority": 0
}
```
- `input` (bắt buộc, string, ≤ 1MB, ≤ `MAX_ENQUEUE_LINES` dòng); `channel_tabs` (tùy chọn, mặc định như trên; giá trị cho phép `videos|shorts|streams`); `priority` (tùy chọn, int −10..10).

Response `202`:
```json
{
  "videos": {
    "added": 2,
    "duplicates": 0,
    "invalid": 1,
    "existing": []
  },
  "sources": [
    { "id": 12, "kind": "channel", "input_url": "https://www.youtube.com/@mychannel", "status": "resolving" }
  ],
  "invalid_lines": ["linh tinh"]
}
```
Trường hợp trùng: `"existing": [{"youtube_video_id":"dQw4w9WgXcQ","job_id":7,"status":"done"}]`.
Không có dòng hợp lệ nào → `422`:
```json
{ "error": { "code": "NO_VALID_URL", "message": "Không có URL YouTube hợp lệ." } }
```

### 5.2 `GET /api/jobs?status=failed&q=minecraft&limit=2&offset=0&sort=queue`
```json
{
  "items": [
    {
      "id": 42,
      "youtube_video_id": "dQw4w9WgXcQ",
      "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
      "source_id": 12,
      "title": "Minecraft survival #12",
      "channel_title": "Kênh của tôi",
      "upload_date": "2021-03-14",
      "duration_sec": 1832,
      "width": 1280,
      "height": 720,
      "status": "failed",
      "priority": 0,
      "attempts": 3,
      "max_attempts": 3,
      "next_attempt_at": null,
      "phase_detail": null,
      "wait_until": null,
      "progress_percent": 0,
      "speed_bps": null,
      "eta_sec": null,
      "selected_format": "136+140",
      "selected_height": 720,
      "estimated_size_bytes": 412345678,
      "file_size_bytes": null,
      "is_streamable": true,
      "error_code": "BOT_DETECTED",
      "error_message": "Sign in to confirm you're not a bot",
      "telegram_chat_id": null,
      "telegram_message_id": null,
      "telegram_link": null,
      "created_at": "2026-12-04T08:00:00.000Z",
      "updated_at": "2026-12-04T08:30:12.345Z",
      "started_at": "2026-12-04T08:29:50.000Z",
      "finished_at": "2026-12-04T08:30:12.345Z"
    }
  ],
  "total": 7,
  "limit": 2,
  "offset": 0
}
```
(Boolean `is_streamable` được serialize `true/false`.)

### 5.3 `GET /api/jobs/{id}`
Như một phần tử `items` + `"logs": [{"id": 910, "level": "error", "message": "...", "created_at": "..."}]` (tối đa 50, mới nhất trước).

### 5.4 Thao tác job
`POST /api/jobs/42/retry` → `200`:
```json
{ "id": 42, "status": "pending" }
```
`POST /api/jobs/retry-failed` → `200`:
```json
{ "retried": 7 }
```
`POST /api/jobs/42/cancel` → `202` `{ "id": 42, "cancelling": true }` (404 nếu không active; 409 `INVALID_TRANSITION` nếu không ở `downloading`/`uploading`).
`DELETE /api/jobs/42` → `204`; job active → `409 JOB_ACTIVE`.
`DELETE /api/jobs?status=failed` → `200` `{ "deleted": 12 }`.

### 5.5 `GET /api/stats`
```json
{
  "total": 1280,
  "pending": 1100,
  "downloading": 0,
  "uploading": 1,
  "done": 172,
  "failed": 7,
  "done_bytes": 53687091200,
  "done_duration_sec": 301200
}
```

### 5.6 `GET /api/worker`
```json
{
  "state": "busy",
  "paused": false,
  "pause_reason": null,
  "current_job_id": 42,
  "phase_detail": "flood_wait",
  "wait_until": "2026-12-04T08:35:00.000Z",
  "consecutive_yt_blocks": 0,
  "next_job_at": null
}
```
`state` ∈ `idle|busy|cooldown|pausing|paused`. `next_job_at` có giá trị khi `cooldown`.
`POST /api/worker/pause` → `200` (trả như `GET /api/worker`, `pause_reason="USER"`). `POST /api/worker/resume` → `200`; `409 LOW_DISK` nếu `free < MIN_FREE_DISK_MB`.

### 5.7 `GET /api/system`
```json
{
  "disk_free_bytes": 5368709120,
  "disk_total_bytes": 21474836480,
  "tmp_used_bytes": 412345678,
  "rss_bytes": 187654144,
  "load1": 0.42,
  "ytdlp_version": "2025.12.01",
  "js_runtime": { "name": "deno", "available": true, "version": "2.6.0" },
  "ffmpeg_available": true,
  "cryptg": true,
  "upload_backend": "telegram",
  "telegram_connected": true,
  "uptime_sec": 86400
}
```

### 5.8 Cookies
`GET /api/settings/cookies`:
```json
{
  "exists": true,
  "size_bytes": 8421,
  "updated_at": "2026-12-04T07:00:00.000Z",
  "youtube_cookie_count": 24,
  "earliest_expiry": "2027-01-10T00:00:00.000Z",
  "expired": false
}
```
`PUT /api/settings/cookies` (multipart, field `file`, ≤ 1MB) → `200` cùng cấu trúc trên. Sai định dạng → `422`:
```json
{ "error": { "code": "COOKIES_INVALID", "message": "Không phải file Netscape cookies.txt hoặc thiếu cookie youtube.com/google.com." } }
```
Quy tắc validate: dòng đầu chứa `Netscape HTTP Cookie File` hoặc `HTTP Cookie File`; ≥ 1 dòng 7 trường phân tách tab với domain kết thúc `youtube.com` hoặc `google.com`; không chứa byte NUL.
`DELETE /api/settings/cookies` → `204`.

### 5.9 `GET /api/sources/{id}`
```json
{
  "id": 12, "kind": "channel", "input_url": "https://www.youtube.com/@mychannel",
  "title": "Kênh của tôi", "status": "ready",
  "total_found": 640, "added": 600, "duplicates": 40, "invalid": 0,
  "error_message": null,
  "created_at": "2026-12-04T08:00:00.000Z", "finished_at": "2026-12-04T08:01:20.000Z"
}
```

## 6. SSE — `GET /api/events`

Định dạng mỗi sự kiện:
```
id: 1024
event: progress
data: {"job_id":42,"phase":"downloading","percent":37.5,"bytes_done":154618822,"bytes_total":412345678,"speed_bps":3145728,"eta_sec":82,"ts":"2026-12-04T08:31:00.000Z"}

```
Bắt đầu stream: `retry: 3000\n\n`. Heartbeat: dòng comment `: ping\n\n` mỗi 15 giây. `id` là bộ đếm tăng dần trong RAM (không replay).

| `event` | Khi nào | `data` |
|---------|---------|--------|
| `hello` | Ngay khi kết nối | `{"worker":{...như GET /api/worker},"active_job":{...job hoặc null},"stats":{...như GET /api/stats},"system":{...rút gọn như event system}}` |
| `progress` | ≤ 1/giây khi tải/upload | `{"job_id","phase":"downloading\|merging\|uploading","percent","bytes_done","bytes_total","speed_bps","eta_sec","ts"}` |
| `job_update` | Mỗi chuyển trạng thái/đổi `phase_detail` | `{"job_id","status","phase_detail","wait_until","title","error_code","error_message","telegram_link","attempts","next_attempt_at"}` |
| `stats` | Sau mỗi thay đổi đếm (debounce 500ms) | như `GET /api/stats` |
| `worker` | Đổi `state`/pause/resume/flood wait | như `GET /api/worker` |
| `system` | Mỗi 5 giây | `{"disk_free_bytes","disk_total_bytes","tmp_used_bytes","rss_bytes","load1","ts"}` |
| `source_update` | Extraction channel/playlist tiến triển (mỗi lô 200) | `{"id","status","total_found","added","duplicates","error_message"}` |
| `log` | Có log mới cho job đang chạy (`warn`/`error` và mốc quan trọng) | `{"job_id","level","message","created_at"}` |

Mã trả về khi quá giới hạn: `503` `{"error":{"code":"SSE_LIMIT","message":"..."}}`.

## 7. Cấu trúc màn hình UI (wireframe ASCII)

> **Lưu ý ưu tiên:** các wireframe dưới đây chỉ mô tả *các vùng chức năng và ID phần tử*. **Bố cục hiển thị, nhãn chữ, màu sắc, biểu tượng và câu chữ chính thức nằm ở `UI_DESIGN_RULES.md`** (wireframe §4.1 thay thế §7.2: 5 thẻ thống kê trở thành *chip lọc*, bảng 6 cột trở thành *danh sách hàng*; các ký hiệu ⏸ ⚙ ✖ ↗ ⚠ ● ✔ trong hình **không** được đưa vào giao diện thật). Khi khác nhau, làm theo `UI_DESIGN_RULES.md`.

### 7.1 Trang đăng nhập `/login`
```
+----------------------------------------------+
|              YT → TG Archiver                |
|----------------------------------------------|
|  Tên đăng nhập  [ admin                  ]   |
|  Mật khẩu       [ ••••••••               ]   |
|  [ Đăng nhập ]                               |
|  (hiện lỗi đỏ: "Sai thông tin" / "Thử lại    |
|   sau 12 phút")                              |
+----------------------------------------------+
```

### 7.2 Dashboard `/`
```
+--------------------------------------------------------------------------------+
| YT → TG Archiver   [● Worker: BUSY]  [⏸ Pause]   Ổ trống: 5.0/20 GB   RAM 180MB |
|                                         [⚙ Cookies]  [Đăng xuất]               |
+--------------------------------------------------------------------------------+
| ⚠ BANNER (chỉ khi paused tự động): "Worker tạm dừng: YouTube chặn (BOT_DETECTED). |
|   Cập nhật cookies rồi bấm Resume."                          [▶ Resume]        |
+--------------------------------------------------------------------------------+
| [Tổng 1280] [Chờ 1100] [Đang chạy 1] [Xong 172] [Lỗi 7]   Đã lưu: 50 GB / 83 giờ |
+--------------------------------------------------------------------------------+
| ĐANG XỬ LÝ #42  Minecraft survival #12                                         |
|  Giai đoạn: Upload lên Telegram   720p · 392 MB                                |
|  [██████████████░░░░░░░░░░] 58.3%   3.1 MB/s   còn ~1m22s                       |
|  (Flood wait: "Đang chờ Telegram 118s" – chỉ khi có)            [✖ Cancel]     |
+--------------------------------------------------------------------------------+
| THÊM VIDEO                                                                     |
|  +--------------------------------------------------------------------------+  |
|  | https://youtu.be/...                                                     |  |
|  | https://www.youtube.com/@mychannel      (mỗi dòng 1 URL/channel/playlist)|  |
|  +--------------------------------------------------------------------------+  |
|  Tab kênh: [x] Videos [x] Shorts [x] Lives      [ Thêm vào hàng đợi ]          |
+--------------------------------------------------------------------------------+
| Lọc: [Tất cả ▾]  Tìm: [ tiêu đề hoặc ID…      ]   [Retry tất cả lỗi] [Xóa đã xong]|
+------+----------------------------+--------+-------+----------+----------------+
| ID   | Tiêu đề                    | Trạng  | Tiến  | Dung     | Thao tác       |
|      |                            | thái   | độ    | lượng    |                |
+------+----------------------------+--------+-------+----------+----------------+
| 42   | Minecraft survival #12     | upload | 58%   | 392 MB   | [Cancel]       |
| 43   | Hướng dẫn…                 | pending| –     | –        | [Xóa]          |
| 7    | Vlog Đà Lạt                | done   | 100%  | 411 MB   | [↗ Telegram]   |
| 9    | Video riêng tư             | failed | –     | –        | [Retry][Chi tiết][Xóa]
+------+----------------------------+--------+-------+----------+----------------+
| « Trước   Trang 1/26   Sau »                                                   |
+--------------------------------------------------------------------------------+
```
- Click hàng → mở modal **Chi tiết job** (`/ui/jobs/{id}`): metadata, định dạng đã chọn, `error_code` + gợi ý, 50 log gần nhất, nút Retry/Xóa.
- Màu trạng thái: theo token `status-*` ở `UI_DESIGN_RULES.md` §3.1 (pending xám nhạt, downloading xanh dương nhạt, uploading hổ phách, done xanh lá, failed đỏ gạch), luôn kèm biểu tượng và chữ. Không dùng màu tím.

### 7.3 Drawer Cài đặt Cookies
```
+--------------------------------------------+
| Cookies YouTube                       [✖]  |
|--------------------------------------------|
| Trạng thái: ✔ Có (24 cookie YouTube)       |
| Cập nhật:   2026-12-04 07:00 UTC           |
| Hết hạn sớm nhất: 2027-01-10               |
| [ Chọn file cookies.txt ] [ Tải lên ]      |
| [ Xóa cookies ]                            |
| Hướng dẫn: dùng tài khoản Google PHỤ…      |
+--------------------------------------------+
```

### 7.4 Quy tắc UI
- Render phía server lần đầu; `#jobs-table` và `#stats` dùng `hx-get="/ui/jobs?..."`, `hx-trigger="load, refresh from:body"`; bộ lọc/tìm kiếm dùng `hx-trigger="input changed delay:400ms"`.
- Hành động (pause, retry, cancel, delete, enqueue, upload cookies) dùng `fetch` trong Alpine, hiển thị toast, rồi `htmx.trigger(...)` làm tươi bảng.
- Format: dung lượng theo MB/GB, tốc độ MB/s, thời gian theo giờ trình duyệt (từ UTC).
- Tiêu đề video luôn escape (NFR-16).
- `#stats` hiển thị *chip lọc + dòng tổng kết*; `#jobs-table` hiển thị *danh sách hàng video* (các ID `#stats`, `#jobs-table`, `#active-job`, `#toasts`, `#modal`, `#drawer` bắt buộc có). Mọi nhãn/câu chữ lấy từ `app/ui_copy.py` theo `UI_DESIGN_RULES.md` §7.
