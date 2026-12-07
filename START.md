# START — Hướng dẫn chạy Dev cục bộ & Deploy lên VPS

Tài liệu này hướng dẫn từng bước để:
1. Chạy & test **YT-to-TG Archiver** trên máy cá nhân (chế độ `dummy` hoặc YouTube + Telegram thật).
2. Deploy & vận hành trên **VPS bằng Docker image dựng sẵn trên GitHub (GHCR)** — không cần build nặng trên VPS 1 vCPU / 512MB RAM.

> **Lưu ý nhanh cho Windows:** Repo này đã có sẵn `.venv` (nếu chưa có, xem Bước 1). Trên **Windows PowerShell 5.1**, không dùng `&&` để nối lệnh — hãy chạy từng dòng hoặc nối bằng `;`.

---

## 1. Chuẩn bị môi trường Python

### Windows (PowerShell)
```powershell
# Nếu chưa có .venv thì tạo mới (Python 3.11–3.13)
python -m venv .venv

# Kích hoạt môi trường ảo
.\.venv\Scripts\Activate.ps1

# Cài thư viện chạy + test + lint
pip install -r requirements-dev.txt
```

### Linux / macOS (Bash/Zsh)
```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

> **Tùy chọn (chỉ cần nếu muốn tải video YouTube thật ở local):** Cài thêm `ffmpeg`/`ffprobe` và `deno` vào `PATH` (trên Windows có thể dùng `winget install Gyan.FFmpeg DenoLand.Deno`). Nếu chỉ chạy bộ test tự động hoặc duyệt giao diện ở chế độ giả lập, **không cần** cài hai công cụ này.

---

## 2. Tạo file `.env` cho môi trường dev cục bộ

Sao chép file mẫu:

```powershell
# Windows PowerShell
Copy-Item .env.example .env
```
```bash
# Linux / macOS
cp .env.example .env
```

Tạo hash mật khẩu đăng nhập Admin:

```powershell
# Windows PowerShell
.\.venv\Scripts\python.exe -m app.cli hash-password
```
```bash
# Linux / macOS
python -m app.cli hash-password
```

Nhập mật khẩu bạn muốn (ví dụ `admin123`), sau đó mở `.env` và chỉnh các dòng quan trọng sau cho chế độ dev không cần Telegram thật:

```dotenv
# Chế độ dev/test cục bộ (không cần token Telegram thật)
APP_ENV=test
UPLOAD_BACKEND=dummy

# Bắt buộc đặt false khi chạy http://127.0.0.1:8080 (không có HTTPS)
COOKIE_SECURE=false

# Tài khoản đăng nhập web
ADMIN_USERNAME=admin
ADMIN_PASSWORD_HASH='scrypt:16384:8:1:...'   # dán chuỗi vừa tạo, giữ nguyên dấu nháy đơn
SESSION_SECRET=dev-local-session-secret-0123456789abcdef

# Giảm thời gian chờ để test nhanh hơn ở local
JOB_COOLDOWN_MIN_SEC=0
JOB_COOLDOWN_MAX_SEC=0
MIN_FREE_DISK_MB=500
DISK_HARD_STOP_MB=100
```

Kiểm tra cấu hình môi trường trước khi chạy:

```powershell
# Windows PowerShell
.\.venv\Scripts\python.exe -m app.cli check-env
```
```bash
# Linux / macOS
python -m app.cli check-env
```

Kết quả mong đợi: thoát mã `0`, in ra `APP_ENV=test`, `UPLOAD_BACKEND=dummy`, `SESSION_SECRET=***set***`, `ADMIN_PASSWORD_HASH=***set***` (không bao giờ lộ giá trị thật).

---

## 3. Chạy server dev cục bộ

> **Quan trọng:** Luôn chạy đúng **`--workers 1`** và **không dùng `--reload`** khi test worker (để tránh chạy 2 vòng lặp worker hoặc mất trạng thái nền).

### Windows (PowerShell)
```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8080 --workers 1
```

### Linux / macOS
```bash
make dev
# (tương đương: uvicorn app.main:app --host 127.0.0.1 --port 8080 --workers 1)
```

Sau khi server lên, mở trình duyệt:
- **Giao diện chính:** `http://127.0.0.1:8080` (tự chuyển sang `/login`)
- **Kiểm tra sức khỏe (không cần đăng nhập):** `http://127.0.0.1:8080/healthz` → trả `{"status":"ok"}`
- **Tài liệu Swagger API (chỉ bật khi `APP_ENV=test`):** `http://127.0.0.1:8080/docs`

---

## 4. Test thủ công trên trình duyệt

1. **Đăng nhập:** Vào `http://127.0.0.1:8080/login`, đăng nhập với `ADMIN_USERNAME` và mật khẩu đã tạo ở Bước 2.
2. **Kiểm tra SSE & bảng điều khiển:** Mở DevTools → tab **Network**, xác nhận chỉ có **1** kết nối `EventSource` tới `/api/events`, và tab **Console** không có lỗi JS.
3. **Thêm video / playlist:** Dán 1–5 URL YouTube (hoặc trộn thêm 1 dòng không hợp lệ để xem thông báo lỗi nhập liệu) → bấm **Thêm vào danh sách**.
   - Nếu máy đã cài `ffmpeg` + `deno` (hoặc `JS_RUNTIME=node`) và có mạng: worker sẽ tự tải qua `yt-dlp` và giả lập gửi lên Telegram bằng `DummyUploader`, sau đó xóa `tmp/job_<id>` và chuyển sang **Đã lưu**.
   - Nếu máy chưa cài `ffmpeg`/`deno`: bạn vẫn test được toàn bộ luồng UI (thêm link, lọc trạng thái, tìm kiếm, bấm xem chi tiết lỗi tiếng Việt + mục gấp "Thông tin kỹ thuật", Thử lại, Xóa khỏi danh sách, Tạm dừng / Tiếp tục).
4. **Test bảo mật nhanh:**
   - Mở cửa sổ ẩn danh → gọi `http://127.0.0.1:8080/api/stats` → trả `401`.
   - Nhập sai mật khẩu 5 lần liên tiếp → lần thứ 6 bị chặn `429` kèm thông báo chờ.
5. **Test cài đặt Cookies:** Bấm nút mở phần **Phiên đăng nhập YouTube** → thử tải lên một file `.txt` bất kỳ → thấy báo lỗi định dạng Netscape (`422`).
6. **Kiểm tra responsive & bàn phím:** Thu nhỏ trình duyệt xuống `390px` (không cuộn ngang); thử điều hướng bằng `Tab` / `Enter` / `Esc`.

---

## 5. Chạy toàn bộ bộ test tự động & kiểm tra chất lượng

Toàn bộ test tự động chạy **hoàn toàn offline** (không gọi YouTube/Telegram thật, mặc định bật `-m "not network"` trong `pyproject.toml`).

### 5.1 Chạy toàn bộ test + đo độ phủ code (coverage)
```powershell
# Windows PowerShell
.\.venv\Scripts\pytest.exe -q --cov=app --cov-report=term-missing
```
```bash
# Linux / macOS
pytest -q --cov=app --cov-report=term-missing
```

### 5.2 Chạy riêng từng nhóm test
```powershell
# Chỉ chạy unit tests (URL, mã lỗi, DB/Repo, format ladder, caption, auth, UI copy/rules)
.\.venv\Scripts\pytest.exe -q tests/unit

# Chỉ chạy integration tests (REST API, SSE, worker pipeline, recovery, security, disk limits, E2E 10 jobs)
.\.venv\Scripts\pytest.exe -q tests/integration

# Kiểm tra quy tắc giao diện & câu chữ tiếng Việt (UI_DESIGN_RULES.md)
.\.venv\Scripts\pytest.exe -q tests/unit/test_ui_copy.py tests/unit/test_ui_rules.py tests/integration/test_pages.py

# Kiểm tra E2E 10 job (ưu tiên, tạm dừng, hủy, thử lại, khởi động lại)
.\.venv\Scripts\pytest.exe -q tests/integration/test_e2e.py
```

### 5.3 Kiểm tra Lint, Format và Script Audit 17 Quy tắc tuyệt đối
```powershell
# Lint & kiểm tra format (Windows PowerShell)
.\.venv\Scripts\ruff.exe check .
.\.venv\Scripts\ruff.exe format --check .

# Tự động format nếu có sửa code
.\.venv\Scripts\ruff.exe check --fix .
.\.venv\Scripts\ruff.exe format .

# Chạy script audit tổng hợp (dùng Git Bash trên Windows)
& "D:\Git\bin\bash.exe" scripts/audit.sh
```
```bash
# Linux / macOS
make lint
make test
bash scripts/audit.sh
```

---

## 6. Chạy & test tải YouTube thật + upload lên Telegram thật (ở dev cục bộ)

Phần này dùng để kiểm chứng toàn bộ luồng thật: **`yt-dlp` tải YouTube → `ffmpeg` ghép `-c copy` & tạo thumbnail → `Telethon` upload lên Telegram Channel → xóa sạch `tmp/`**.

### Bước 6.1 — Cài `ffmpeg` / `ffprobe` và `deno` (bắt buộc để tải YouTube thật)

**Windows (PowerShell):**
```powershell
winget install Gyan.FFmpeg
winget install DenoLand.Deno
```
Đóng rồi **mở lại terminal PowerShell mới** để cập nhật `PATH`, sau đó kiểm tra:
```powershell
ffmpeg -version
ffprobe -version
deno --version
```
*(Nếu cài `deno` ở thư mục riêng không có trong `PATH`, có thể điền thẳng đường dẫn vào biến `JS_RUNTIME_PATH` trong `.env`, ví dụ `JS_RUNTIME_PATH=C:\Users\<user>\.deno\bin\deno.exe`.)*

**Linux (Ubuntu/Debian) / macOS:**
```bash
# Ubuntu/Debian
sudo apt-get update && sudo apt-get install -y ffmpeg
curl -fsSL https://deno.land/install.sh | sh

# macOS (Homebrew)
brew install ffmpeg deno
```

### Bước 6.2 — Lấy 4 thông tin Telegram (Bot Token)

1. **`TG_API_ID` và `TG_API_HASH`:**
   - Đăng nhập [my.telegram.org](https://my.telegram.org) → **API development tools** → tạo 1 app bất kỳ → copy `api_id` (số) và `api_hash` (32 ký tự).
   - *(Chỉ dùng để định danh ứng dụng MTProto; hệ thống đăng nhập bằng Bot Token, không đụng phiên tài khoản cá nhân.)*
2. **`TG_BOT_TOKEN`:**
   - Nhắn **@BotFather** → `/newbot` → lấy token dạng `123456789:AA...`.
3. **`TG_CHANNEL_ID`:**
   - Tạo 1 **Channel Telegram** (nên để **Private** để lưu trữ riêng tư).
   - **Cách thêm bot vào channel private:** Mở channel → bấm tên channel → **Manage Channel** → **Administrators** → **Add Admin** → tìm `@username` của bot → bật quyền **Post Messages** (nên bật thêm **Delete Messages** để `verify-telegram` tự xóa tin nhắn thử) → **Save**. *(Telegram bắt buộc thêm bot làm Admin trong channel, không thêm được làm thành viên thường.)*
   - Gửi 1 tin nhắn bất kỳ vào channel → nhấp phải tin nhắn → **Copy Message Link** (dạng `https://t.me/c/1234567890/2`) → ghép thêm `-100` ở đầu thành **`-1001234567890`**.
   - *(Nếu là channel public thì điền thêm `TG_CHANNEL_USERNAME` không có `@`.)*

### Bước 6.3 — Cập nhật `.env` sang chế độ upload thật

Mở `.env` và điền:

```dotenv
# ===== Bật upload Telegram thật =====
UPLOAD_BACKEND=telegram
TG_API_ID=12345678
TG_API_HASH=your_32_char_api_hash
TG_BOT_TOKEN=123456789:AAxxxxxxxxxxxxxxxxxxxxxxxxxxx
TG_CHANNEL_ID=-1001234567890
TG_CHANNEL_USERNAME=

# ===== Web auth (local HTTP) =====
APP_ENV=test
COOKIE_SECURE=false
ADMIN_USERNAME=admin
ADMIN_PASSWORD_HASH='scrypt:16384:8:1:...'
SESSION_SECRET=dev-local-session-secret-0123456789abcdef

# ===== Giới hạn dev =====
MIN_FREE_DISK_MB=500
DISK_HARD_STOP_MB=100
JOB_COOLDOWN_MIN_SEC=2
JOB_COOLDOWN_MAX_SEC=5
```

### Bước 6.4 — Kiểm tra môi trường & kết nối Telegram trước khi chạy server

```powershell
# 1. Kiểm tra đủ ffmpeg, deno, cryptg và biến .env
.\.venv\Scripts\python.exe -m app.cli check-env
```
Xác nhận đầu ra có:
- `UPLOAD_BACKEND=telegram`
- `ffmpeg_available=True`
- `js_runtime={'name': 'deno', 'available': True, ...}` *(hoặc `JS_RUNTIME=node` nếu dùng Node.js ở local)*
- `cryptg=True`

```powershell
# 2. Gửi thử tin nhắn lên channel Telegram
.\.venv\Scripts\python.exe -m app.cli verify-telegram
```
Kỳ vọng: in tên bot (`Bot: @...`), tên channel, `post messages = OK`, và `Test message sent and deleted OK.` (hoặc `Test message sent` nếu bot chưa có quyền xóa).
> Nếu gặp lỗi `Cannot find any entity`: kiểm tra lại bot đã được thêm làm **Administrator** trong channel chưa, `TG_CHANNEL_ID` đã có tiền tố `-100` chưa, và thử nhắn 1 tin thủ công vào channel rồi chạy lại.

### Bước 6.5 — Chạy server & test thực tế `1 → 3` video

1. Khởi động server:
   ```powershell
   .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8080 --workers 1
   ```
2. Mở `http://127.0.0.1:8080`, đăng nhập, dán **1 link video YouTube ngắn (< 3 phút)** → bấm **Thêm vào danh sách**.
3. Quan sát trực tiếp trên giao diện (không cần F5):
   - Thẻ **Đang xử lý** tách rõ 2 bước: **`1. Tải về`** (`Bước 1/2: Đang tải về`, kèm dung lượng `MB / MB`, tốc độ `MB/s`) → sau khi tải xong chuyển thành **`1. Tải về (đã xong)`** và **`2. Gửi lên Telegram`** (`Bước 2/2: Đang gửi lên Telegram`, progress chạy `0% → 100%` riêng cho pha upload).
   - Khi xong: video chuyển sang **Đã lưu**, có nút **Mở trên Telegram**.
4. Kiểm tra kết quả trên Telegram Channel:
   - Video phát trực tiếp được (streaming), đúng thời lượng và có ảnh thu nhỏ (thumbnail).
   - Caption có tiêu đề, ngày đăng, tên kênh, link gốc và hashtag `#yt_<ID>`.
5. Kiểm tra thư mục tạm đã được dọn sạch:
   ```powershell
   Get-ChildItem .\tmp -Force   # chỉ còn .gitkeep, không còn thư mục job_*
   ```
6. Nếu gặp lỗi YouTube chặn bot (`BOT_DETECTED`) hoặc video giới hạn tuổi (`AGE_RESTRICTED`):
   - Dùng **tài khoản Google phụ**, mở cửa sổ ẩn danh → đăng nhập YouTube → vào `https://www.youtube.com/robots.txt` → xuất `cookies.txt` định dạng Netscape bằng tiện ích *Get cookies.txt LOCALLY* → đóng ngay cửa sổ ẩn danh.
   - Trên giao diện web, mở mục **Phiên đăng nhập YouTube** → tải file `cookies.txt` lên → bấm **Tiếp tục** (nếu worker đang tạm dừng) → bấm **Thử lại**.

---

## 7. Deploy & vận hành trên VPS bằng Docker image từ GitHub (GHCR)

Repo đã có sẵn luồng **GitHub Actions CI/CD** (`.github/workflows/ci-cd.yml`): mỗi lần push lên `main` (hoặc tạo tag `v*`, hoặc bấm **Run workflow** trên GitHub), GitHub sẽ tự chạy `ruff` + `audit.sh` + `pytest`, build image `linux/amd64` kèm sẵn `ffmpeg`, `ffprobe`, `deno`, `cryptg`, `yt-dlp`, smoke-test trong container rồi push lên:

```text
ghcr.io/personal-tool-app/yt-to-tg-archiver:latest
```

Trên VPS (1 vCPU / RAM nhỏ), bạn **không cần build Docker tại chỗ**, chỉ cần pull image dựng sẵn và chạy.

### Bước 7.1 — Cài đặt lần đầu trên VPS

```bash
# 1. Clone repo về VPS
git clone https://github.com/personal-tool-app/yt-to-tg-archiver.git
cd yt-to-tg-archiver

# 2. Đảm bảo thư mục data/ và tmp/ thuộc UID 1000 (user `app` trong container)
mkdir -p data tmp
sudo chown -R 1000:1000 data tmp

# 3. Tạo file .env production
cp .env.example .env
chmod 600 .env
```

Mở `.env` và điền đầy đủ:
- `APP_ENV=production`
- `COOKIE_SECURE=true` *(khi chạy sau Nginx/Caddy HTTPS; đặt `false` nếu tạm truy cập HTTP qua SSH tunnel)*
- `UPLOAD_BACKEND=telegram`
- `TG_API_ID`, `TG_API_HASH`, `TG_BOT_TOKEN`, `TG_CHANNEL_ID` (và `TG_CHANNEL_USERNAME` nếu channel public)
- `SESSION_SECRET` (tạo ngẫu nhiên `>= 32` ký tự: `openssl rand -hex 32`)
- `ADMIN_USERNAME=admin`

### Bước 7.2 — Pull package từ GitHub (GHCR) & khởi động Docker

```bash
# Nếu GitHub Package đang để Private, đăng nhập GHCR 1 lần bằng PAT có quyền `read:packages`:
# (Nếu đã chuyển Package sang Public trên GitHub thì bỏ qua lệnh login này)
echo "<GITHUB_PAT_READ_PACKAGES>" | docker login ghcr.io -u <github-username> --password-stdin

# 1. Kéo image đã build sẵn từ GitHub (không build trên VPS)
docker compose pull

# 2. Tạo hash mật khẩu admin bằng chính image vừa kéo, rồi dán vào ADMIN_PASSWORD_HASH='...' trong .env
make hash-password

# 3. Kiểm tra kết nối Telegram Bot tới Channel
make verify-telegram

# 4. Khởi động container (không build cục bộ)
docker compose up -d --no-build

# 5. Kiểm tra hoạt động
docker compose ps
curl -fsS http://127.0.0.1:8080/healthz
```

> Sau khi container lên ở `127.0.0.1:8080`, cấu hình reverse proxy HTTPS bằng mẫu sẵn trong `deploy/nginx.conf.example` hoặc `deploy/Caddyfile.example` (nhớ giữ cấu hình tắt buffering cho `/api/events` SSE).

### Bước 7.3 — Cập nhật bản mới trên VPS

**Cách 1 — Pull thủ công (2 lệnh):**
```bash
cd yt-to-tg-archiver
make deploy
# tương đương: docker compose pull && docker compose up -d --no-build --remove-orphans
```

**Cách 2 — Tự động deploy qua SSH mỗi khi push lên `main` (tùy chọn):**
Trên GitHub repo → **Settings → Secrets and variables → Actions**:
1. Tab **Variables** → tạo biến `VPS_DEPLOY_ENABLED` = `true`.
2. Tab **Secrets** → tạo các secret:
   - `VPS_HOST`: IP hoặc domain VPS
   - `VPS_USER`: user SSH (có quyền chạy `docker`)
   - `VPS_SSH_KEY`: nội dung private key SSH
   - `VPS_APP_DIR`: đường dẫn thư mục repo trên VPS (vd `/opt/yt-to-tg-archiver`)
   - `VPS_PORT`: *(tùy chọn, mặc định `22`)*
   - `GHCR_PULL_USER` và `GHCR_PULL_TOKEN`: *(tùy chọn, chỉ cần nếu package GHCR để Private và VPS chưa đăng nhập sẵn)*

### Bước 7.4 — Cập nhật `yt-dlp` mà không làm nóng VPS
- CI/CD đã đặt lịch tự rebuild `--no-cache` mỗi **Chủ nhật 10:00 giờ VN** (`0 3 * * 0` UTC) để lấy `yt-dlp` mới nhất.
- Cần cập nhật ngay lập tức: vào GitHub → **Actions → CI/CD → Run workflow** → tích chọn **`Rebuild without Docker cache (update yt-dlp)`** → chạy xong pull lại trên VPS bằng `make deploy`.
- Cần rollback về một commit cũ: đặt `APP_IMAGE=ghcr.io/personal-tool-app/yt-to-tg-archiver:sha-<7-ký-tự>` trong `.env` rồi chạy `make deploy`.

---

## 8. Các lệnh CLI hữu ích khác

```powershell
# Sao lưu SQLite an toàn (tự giữ 7 bản mới nhất trong data/backups/)
.\.venv\Scripts\python.exe -m app.cli backup-db
```
```bash
# Trên VPS (Docker)
make backup
make logs
```

---

## 9. Khắc phục lỗi thường gặp

| Triệu chứng | Nguyên nhân | Cách xử lý |
|-------------|-------------|------------|
| Đăng nhập xong nhưng bị đá về `/login` liên tục | `COOKIE_SECURE=true` trong `.env` khi đang truy cập `http://127.0.0.1:8080` (không có HTTPS) | Đổi `COOKIE_SECURE=false` trong `.env` và khởi động lại server |
| Khởi động báo lỗi thiếu `TG_API_ID` / `SESSION_SECRET` | `APP_ENV=production` và `UPLOAD_BACKEND=telegram` trong `.env` | Với dev cục bộ, đặt `APP_ENV=test` và `UPLOAD_BACKEND=dummy` |
| Log hiện cảnh báo `ffmpeg/ffprobe not found` hoặc `deno is not available` | Máy dev chưa cài `ffmpeg`/`deno` vào `PATH` | Không ảnh hưởng chạy `pytest` hay duyệt UI; cài `ffmpeg` + `deno` nếu muốn tải video YouTube thật |
| Chạy `bash scripts/audit.sh` trên Windows báo lỗi WSL | Lệnh `bash` mặc định trỏ vào WSL chưa cài distro | Gọi trực tiếp Git Bash: `& "D:\Git\bin\bash.exe" scripts/audit.sh` |
| Muốn xóa sạch dữ liệu test cục bộ để làm lại từ đầu | Dữ liệu SQLite nằm trong `data/` | Dừng server rồi xóa các file `data/archiver.db*` (không xóa `.gitkeep`) và khởi động lại |
