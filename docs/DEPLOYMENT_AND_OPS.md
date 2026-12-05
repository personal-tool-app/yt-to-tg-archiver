# DEPLOYMENT_AND_OPS — Triển khai & vận hành

## 1. Điều kiện tiên quyết trên VPS

```bash
free -m                 # RAM trống ~1GB, swap ~2GB
df -h /                 # dung lượng trống; xác định MAX_FILE_SIZE_MB hợp lý (xem §3.3)
nproc                   # 1
docker --version && docker compose version    # Docker Engine + Compose v2
```
Cài Docker nếu chưa có (Ubuntu/Debian): làm theo hướng dẫn chính thức tại docs.docker.com/engine/install rồi `sudo usermod -aG docker $USER` và đăng nhập lại.

Khuyến nghị hệ thống (tùy chọn):
```bash
sudo sysctl vm.swappiness=10                      # ít đẩy RAM ra swap
echo 'vm.swappiness=10' | sudo tee /etc/sysctl.d/99-swappiness.conf
```

## 2. Lấy mã nguồn & chuẩn bị thư mục

```bash
git clone <repo-của-bạn> /opt/yt-to-tg-archiver && cd /opt/yt-to-tg-archiver
mkdir -p data tmp
sudo chown -R 1000:1000 data tmp        # container chạy UID 1000
cp .env.example .env && chmod 600 .env
```

## 3. Cấu hình `.env`

### 3.1 Bảng biến môi trường (nguồn sự thật)

| Biến | Bắt buộc | Mặc định | Ý nghĩa |
|------|----------|----------|---------|
| **Telegram** | | | |
| `TG_API_ID` | ✔ | — | App `api_id` từ my.telegram.org |
| `TG_API_HASH` | ✔ | — | App `api_hash` |
| `TG_BOT_TOKEN` | ✔ | — | Token từ @BotFather |
| `TG_CHANNEL_ID` | ✔ | — | ID channel dạng `-100xxxxxxxxxx` |
| `TG_CHANNEL_USERNAME` | | *(rỗng)* | Nếu channel public: username không có `@` (dùng tạo link `t.me/<username>/<id>`) |
| `TG_SESSION_NAME` | | `archiver_bot` | Tên file session trong `DATA_DIR` |
| `TG_MAX_FLOOD_RETRIES` | | `5` | Số lần thử lại sau FloodWait |
| `UPLOAD_BACKEND` | | `telegram` | `telegram` hoặc `dummy` (dev/test, không upload thật) |
| **Xác thực web** | | | |
| `ADMIN_USERNAME` | | `admin` | Tên đăng nhập |
| `ADMIN_PASSWORD_HASH` | ✔ | — | Hash scrypt, tạo bằng CLI (§4) |
| `SESSION_SECRET` | ✔ | — | Chuỗi ngẫu nhiên ≥ 32 byte (`openssl rand -hex 32`) |
| `SESSION_MAX_AGE_HOURS` | | `72` | Hạn session |
| `COOKIE_SECURE` | | `true` | `true` khi chạy sau HTTPS; `false` chỉ khi dev qua HTTP |
| **Server** | | | |
| `APP_ENV` | | `production` | `production` hoặc `test` (`test` cho phép thiếu `SESSION_SECRET`/`ADMIN_PASSWORD_HASH` khi chạy test) |
| `APP_HOST` | | `127.0.0.1` | (Docker đặt `0.0.0.0` trong compose) |
| `APP_PORT` | | `8080` | |
| `LOG_LEVEL` | | `INFO` | `DEBUG/INFO/WARNING/ERROR` |
| `SSE_MAX_CLIENTS` | | `5` | |
| `SSE_PROGRESS_INTERVAL_SEC` | | `1.0` | Chu kỳ tối thiểu giữa 2 event `progress` |
| `MAX_ENQUEUE_LINES` | | `5000` | Số dòng tối đa mỗi lần thêm |
| **Đường dẫn** | | | |
| `DATA_DIR` | | `./data` | (Docker: `/app/data`) |
| `TMP_DIR` | | `./tmp` | (Docker: `/app/tmp`) |
| `DB_PATH` | | `${DATA_DIR}/archiver.db` | |
| `COOKIES_PATH` | | `${DATA_DIR}/cookies.txt` | |
| **Giới hạn tài nguyên** | | | |
| `MAX_FILE_SIZE_MB` | | `1900` | Trần kích thước file (MiB). **Phải ≤ 1950** |
| `RESOLUTION_LADDER` | | `720,480,360,240` | Bậc thang độ phân giải (giảm dần) |
| `MIN_FREE_DISK_MB` | | `1024` | Dưới mức này → auto-pause `LOW_DISK` |
| `DISK_SAFETY_MB` | | `300` | Đệm an toàn trong công thức `need` |
| `DISK_HARD_STOP_MB` | | `200` | Đang tải mà dưới mức này → hủy job |
| **yt-dlp** | | | |
| `YTDLP_SLEEP_MIN_SEC` | | `5` | `sleep_interval` |
| `YTDLP_SLEEP_MAX_SEC` | | `15` | `max_sleep_interval` |
| `YTDLP_RATE_LIMIT` | | *(rỗng)* | Giới hạn tải, ví dụ `4M` (≈4MB/s) để nhường mạng cho app khác |
| `YTDLP_SOCKET_TIMEOUT_SEC` | | `30` | |
| `JS_RUNTIME` | | `deno` | `deno` \| `node` \| `quickjs` \| `bun` |
| `JS_RUNTIME_PATH` | | *(rỗng)* | Đường dẫn tuyệt đối nếu không nằm trong `PATH` |
| **Worker** | | | |
| `JOB_COOLDOWN_MIN_SEC` | | `5` | Nghỉ tối thiểu giữa 2 job |
| `JOB_COOLDOWN_MAX_SEC` | | `20` | Nghỉ tối đa |
| `JOB_MAX_ATTEMPTS` | | `3` | Lần thử tối đa/job |
| `RETRY_BACKOFF_BASE_SEC` | | `60` | `delay = min(base × 2^(attempts−1), max)` |
| `RETRY_BACKOFF_MAX_SEC` | | `1800` | |
| `YT_BLOCK_THRESHOLD` | | `3` | Số job lỗi chặn liên tiếp trước khi auto-pause |
| `DB_PROGRESS_FLUSH_SEC` | | `5` | Chu kỳ ghi tiến độ xuống SQLite |

### 3.2 `.env.example` (đưa nguyên văn vào repo)
```dotenv
# ===== Telegram =====
TG_API_ID=
TG_API_HASH=
TG_BOT_TOKEN=
TG_CHANNEL_ID=-100
TG_CHANNEL_USERNAME=
TG_SESSION_NAME=archiver_bot
TG_MAX_FLOOD_RETRIES=5
UPLOAD_BACKEND=telegram

# ===== Web auth =====
ADMIN_USERNAME=admin
# Tạo bằng: python -m app.cli hash-password   (giữ nguyên dấu nháy đơn)
ADMIN_PASSWORD_HASH=''
SESSION_SECRET=
SESSION_MAX_AGE_HOURS=72
COOKIE_SECURE=true

# ===== Server =====
APP_ENV=production
APP_HOST=127.0.0.1
APP_PORT=8080
LOG_LEVEL=INFO
SSE_MAX_CLIENTS=5
SSE_PROGRESS_INTERVAL_SEC=1.0
MAX_ENQUEUE_LINES=5000

# ===== Paths (Docker compose ghi đè thành /app/...) =====
DATA_DIR=./data
TMP_DIR=./tmp
DB_PATH=./data/archiver.db
COOKIES_PATH=./data/cookies.txt

# ===== Limits =====
MAX_FILE_SIZE_MB=1900
RESOLUTION_LADDER=720,480,360,240
MIN_FREE_DISK_MB=1024
DISK_SAFETY_MB=300
DISK_HARD_STOP_MB=200

# ===== yt-dlp =====
YTDLP_SLEEP_MIN_SEC=5
YTDLP_SLEEP_MAX_SEC=15
YTDLP_RATE_LIMIT=
YTDLP_SOCKET_TIMEOUT_SEC=30
JS_RUNTIME=deno
JS_RUNTIME_PATH=

# ===== Worker =====
JOB_COOLDOWN_MIN_SEC=5
JOB_COOLDOWN_MAX_SEC=20
JOB_MAX_ATTEMPTS=3
RETRY_BACKOFF_BASE_SEC=60
RETRY_BACKOFF_MAX_SEC=1800
YT_BLOCK_THRESHOLD=3
DB_PROGRESS_FLUSH_SEC=5
```

### 3.3 Chọn `MAX_FILE_SIZE_MB` theo ổ cứng
Đỉnh dùng ổ ≈ `2.1 × kích thước video + DISK_SAFETY_MB`. Với ổ trống `F` MB:
```
MAX_FILE_SIZE_MB ≈ min(1900, (F − MIN_FREE_DISK_MB) / 2.1 − 150)
```
Ví dụ `F = 6000` → `(6000−1024)/2.1−150 ≈ 2220` → dùng 1900. Với `F = 3500` → `≈ 1000`. Video lớn hơn mức này sẽ tự hạ độ phân giải hoặc `failed FILE_TOO_LARGE`.

## 4. Lấy thông tin Telegram

### 4.1 `TG_API_ID` và `TG_API_HASH`
1. Đăng nhập https://my.telegram.org bằng số điện thoại của bạn.
2. Vào **API development tools** → tạo ứng dụng (tên/short name tùy ý).
3. Copy `App api_id` (số) và `App api_hash` (chuỗi hex 32 ký tự).
> Hai giá trị này chỉ định danh "ứng dụng". Hệ thống đăng nhập bằng **Bot Token**, nên không tạo phiên đăng nhập trên tài khoản cá nhân của bạn.

### 4.2 `TG_BOT_TOKEN`
1. Mở chat với **@BotFather** → `/newbot` → đặt tên và username (kết thúc bằng `bot`).
2. Copy token dạng `123456789:AA...`. **Không chia sẻ token.**

### 4.3 Tạo channel lưu trữ và lấy `TG_CHANNEL_ID`
1. Tạo **Channel** (nên để **Private**).
2. Channel → *Administrators* → *Add Administrator* → tìm bot → bật tối thiểu **Post Messages** (cũng nên bật *Edit Messages* và *Delete Messages* nếu muốn dọn thủ công sau này) → Lưu.
3. Lấy ID:
   - **Cách A (link tin nhắn):** nhấp phải một tin nhắn trong channel → *Copy Message Link*, dạng `https://t.me/c/1234567890/5`. ID = `-100` + `1234567890` → `-1001234567890`.
   - **Cách B (Telegram Web K):** mở channel trên web.telegram.org/k; phần sau dấu `#` trên URL chính là ID (`-100...`).
4. Nếu channel public, điền thêm `TG_CHANNEL_USERNAME`.

### 4.4 Kiểm tra
```bash
docker compose run --rm --entrypoint python archiver -m app.cli verify-telegram
```
Kỳ vọng: in tên bot, tên channel, quyền "post messages = OK", và gửi/xóa 1 tin nhắn thử (nếu bot có quyền xóa; nếu không chỉ gửi và báo message id). Lỗi `Cannot find any entity`: kiểm tra bot đã là admin, ID đúng, thử đăng 1 tin nhắn thủ công trong channel rồi chạy lại.

## 5. Mật khẩu & secret

```bash
# Hash mật khẩu (nhập tương tác, KHÔNG echo)
docker compose run --rm --entrypoint python archiver -m app.cli hash-password
# → in ra: scrypt:16384:8:1:<salt>:<hash>   (dán vào ADMIN_PASSWORD_HASH='...')

# Session secret
openssl rand -hex 32     # dán vào SESSION_SECRET
```
(Nếu chưa build image: `docker compose build` trước.)

## 6. Xuất `cookies.txt` (tài khoản Google PHỤ)

> Dùng **tài khoản Google phụ**, không dùng tài khoản chính (có rủi ro bị YouTube đánh dấu/khóa khi dùng cookies cho tải tự động).

Quy trình khuyến nghị (cookies không bị xoay vòng làm hỏng):
1. Mở **cửa sổ ẩn danh/riêng tư** mới và đăng nhập YouTube bằng tài khoản phụ.
2. Trong **cùng tab đó**, mở `https://www.youtube.com/robots.txt` (trang tĩnh, không phát sinh xoay cookie).
3. Dùng tiện ích xuất cookies (ví dụ *Get cookies.txt LOCALLY*) → xuất cookies của `youtube.com` ở định dạng **Netscape**.
4. **Đóng ngay cửa sổ ẩn danh** (không dùng lại tài khoản trong trình duyệt đó, để phiên không bị YouTube xoay cookie).
5. Nạp vào hệ thống bằng 1 trong 2 cách:
   - Giao diện: ⚙ Cookies → chọn file → Tải lên.
   - Thư mục mount: `scp cookies.txt user@vps:/opt/yt-to-tg-archiver/data/cookies.txt && chmod 600 data/cookies.txt && sudo chown 1000:1000 data/cookies.txt`.

Thời điểm cần cập nhật: khi gặp `BOT_DETECTED`, `AGE_RESTRICTED`, `COOKIES_EXPIRED`. Sau khi cập nhật: **Resume** → **Retry tất cả lỗi**.

## 7. Build & chạy

```bash
docker compose build
docker compose up -d
docker compose logs -f --tail=100
curl -s http://127.0.0.1:8080/healthz      # {"status":"ok"}
```
Lần chạy đầu: khi khởi động, log phải hiển thị: phiên bản yt-dlp, JS runtime OK, `cryptg` OK, Telethon kết nối OK, `recovered 0 jobs`.

### Kiểm thử đầu tiên (bắt buộc trước khi dán hàng loạt)
1. Đăng nhập, thêm **1 video ngắn (< 5 phút)**.
2. Quan sát: `pending → downloading → uploading → done`; mở link Telegram, kiểm tra xem được ngay (streaming), có thumbnail, caption đúng.
3. `ls tmp/` rỗng; `docker stats --no-stream` RAM < 300MB.
4. Thêm 3 video nữa rồi mới dán hàng loạt.

## 8. Reverse proxy (HTTPS)

App chỉ lắng nghe `127.0.0.1:8080`. Bắt buộc HTTPS trước khi mở ra Internet.

### 8.1 Caddy (đơn giản nhất, tự cấp TLS)
`/etc/caddy/Caddyfile`:
```caddy
archiver.example.com {
    encode gzip
    request_body {
        max_size 2MB
    }
    reverse_proxy 127.0.0.1:8080 {
        flush_interval -1          # không buffer SSE
        transport http {
            read_timeout 1h
        }
    }
}
```

### 8.2 Nginx
```nginx
limit_req_zone $binary_remote_addr zone=login:1m rate=5r/m;

server {
    listen 443 ssl http2;
    server_name archiver.example.com;
    # ssl_certificate ... (certbot)

    client_max_body_size 2m;

    location = /login {
        limit_req zone=login burst=5 nodelay;
        proxy_pass http://127.0.0.1:8080;
        include /etc/nginx/proxy_params;
    }

    location /api/events {            # SSE
        proxy_pass http://127.0.0.1:8080;
        proxy_http_version 1.1;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_cache off;
        proxy_read_timeout 3600s;
        chunked_transfer_encoding off;
        include /etc/nginx/proxy_params;
    }

    location / {
        proxy_pass http://127.0.0.1:8080;
        include /etc/nginx/proxy_params;
    }
}
```
(`/etc/nginx/proxy_params` đặt `Host`, `X-Forwarded-For`, `X-Forwarded-Proto`.) Cấp chứng chỉ bằng `certbot --nginx`.

### 8.3 Phương án không mở cổng
Dùng VPN mesh (ví dụ Tailscale) hoặc SSH tunnel: `ssh -L 8080:127.0.0.1:8080 user@vps` rồi mở `http://localhost:8080` (đặt `COOKIE_SECURE=false` trong trường hợp này).

## 9. Vận hành hàng ngày

### 9.1 Lệnh thường dùng
```bash
docker compose ps
docker compose logs -f --tail=200
docker stats --no-stream
df -h / && du -sh tmp data
docker compose restart archiver           # an toàn: job dở sẽ về pending
docker compose down                       # dừng sạch (stop_grace_period 60s)
```
Makefile tương ứng: `make up`, `make logs`, `make ps`, `make down`, `make restart`.

### 9.2 Cập nhật yt-dlp (làm **hàng tuần**, hoặc ngay khi nhiều job `NO_COMPATIBLE_FORMAT`/`BOT_DETECTED`)
Chính thức (bền vững):
```bash
make update-ytdlp      # = docker compose build --no-cache --pull archiver && docker compose up -d archiver
```
Hotfix nhanh (mất khi tái tạo container, còn sau `restart`):
```bash
docker compose exec archiver pip install --user -U "yt-dlp[default]"
docker compose restart archiver
```
Nếu ổ cứng quá chật để build image mới: `docker image prune -f` trước khi build.

### 9.3 Sao lưu
```bash
docker compose exec archiver python -m app.cli backup-db     # ghi data/backups/archiver-<timestamp>.db, giữ 7 bản
```
Cron hằng ngày (host): `0 4 * * * cd /opt/yt-to-tg-archiver && docker compose exec -T archiver python -m app.cli backup-db`.
Sao lưu thêm `data/archiver_bot.session` và `.env` ở nơi an toàn (ngoài VPS).

### 9.4 Chạy "ban đêm" để không ảnh hưởng 2 web app khác
- Dùng nút Pause ban ngày, Resume ban đêm; hoặc cron gọi API (cần cookie session) — ngoài MVP.
- Đặt `YTDLP_RATE_LIMIT=4M` để chừa băng thông.
- Quan sát `docker stats`; nếu 2 app kia chậm: hạ `cpus` xuống `0.4` trong compose rồi `docker compose up -d`.

### 9.5 Xử lý sự cố

| Triệu chứng | Nguyên nhân thường gặp | Cách xử lý |
|-------------|------------------------|-----------|
| Banner `YOUTUBE_BLOCKED` | Bot-check/IP bị giới hạn | Cập nhật cookies (§6); cập nhật yt-dlp (§9.2); tăng `YTDLP_SLEEP_*`; chờ 1–2 giờ; Resume |
| Hàng loạt `NO_COMPATIBLE_FORMAT` | yt-dlp cũ hoặc thiếu JS runtime | `/api/system` xem `js_runtime.available`; cập nhật yt-dlp |
| Banner `TELEGRAM_AUTH` | Token sai/bot không còn là admin/ID sai | Chạy `verify-telegram`; sửa `.env`; `docker compose up -d` |
| Banner `LOW_DISK` | Ổ gần đầy | `docker image prune -f`, dọn log/app khác; hạ `MAX_FILE_SIZE_MB`; Resume |
| Upload cực chậm, CPU cao | Thiếu `cryptg` | `/api/system.cryptg=false` → rebuild image, kiểm tra `pip install cryptg` |
| Container bị `OOMKilled` | Đỉnh RAM vượt 512MB | `docker inspect -f '{{.State.OOMKilled}}' yt-tg-archiver`; thử `JS_RUNTIME=quickjs`; tăng `mem_limit` lên `640m` nếu còn RAM trống |
| Job kẹt `uploading` rất lâu | FloodWait dài/mạng chập chờn | Xem log; Cancel rồi Retry; kiểm tra `wait_until` |
| `Permission denied` ghi `data/` | Sai owner | `sudo chown -R 1000:1000 data tmp` |
| UI không cập nhật realtime | Proxy buffer SSE | Kiểm tra `proxy_buffering off` / `flush_interval -1` |
| Không đăng nhập được (cookie không lưu) | `COOKIE_SECURE=true` nhưng truy cập qua HTTP | Dùng HTTPS hoặc đặt `false` (chỉ khi tunnel) |

## 10. Checklist bảo mật vận hành

- [ ] `.env` quyền `0600`, không commit (`.gitignore` có `.env`, `data/`, `tmp/`).
- [ ] Cổng 8080 chỉ bind `127.0.0.1`; ufw chỉ mở 22/80/443.
- [ ] HTTPS bật, `COOKIE_SECURE=true`.
- [ ] Mật khẩu admin ≥ 14 ký tự, lưu hash scrypt.
- [ ] Channel Telegram để Private; bot chỉ có quyền tối thiểu.
- [ ] Tài khoản Google **phụ** cho cookies; không dùng lại trên trình duyệt cá nhân.
- [ ] SSH dùng key, tắt đăng nhập mật khẩu (khuyến nghị fail2ban).
- [ ] Sao lưu `archiver.db`, `archiver_bot.session`, `.env` định kỳ.
- [ ] Sau khi **xong toàn bộ** đợt di cư: `docker compose down`, thu hồi token (BotFather `/revoke`), xóa `cookies.txt`, đăng xuất tài khoản phụ.

## 11. Kết thúc đợt di cư — xác minh trước khi xóa kênh YouTube

1. Lọc `failed`: xử lý hết (retry hoặc chấp nhận bỏ).
2. Đối chiếu số lượng: `Xong` = số video của kênh (trừ video chủ ý bỏ).
3. Lấy ngẫu nhiên 10 video trong Telegram, tua thử, kiểm tra tiếng/hình.
4. Tìm kiếm trong Telegram bằng `#yt_<ID>` để chắc chắn tra cứu hoạt động.
5. Chỉ **sau đó** mới xóa kênh YouTube.
