# YT-to-TG Archiver — Bộ tài liệu Spec-Driven Development

Bộ tài liệu này mô tả đầy đủ một web app **tự động tải video YouTube về VPS rồi đẩy lên Telegram Channel** để lưu trữ, tối ưu cho **VPS 1 vCPU / ~1GB RAM trống / ổ cứng nhỏ**. Tài liệu được viết để **AI Coding Agent** (Claude Code, Cursor, Windsurf, Codex) đọc và triển khai từng bước mà không cần hỏi lại.

## Thứ tự đọc

| # | File | Đọc để biết | Ai đọc |
|---|------|-------------|--------|
| 1 | `CONTEXT.md` | Bài toán, giới hạn hạ tầng, giả định, MVP vs tương lai | Người + Agent |
| 2 | `BUSINESS_ANALYSIS.md` | Người dùng, user stories, luồng, tiêu chí nghiệm thu | Người + Agent |
| 3 | `SRS.md` | Yêu cầu chức năng/phi chức năng, edge cases, **bảng mã lỗi** | Agent |
| 4 | `TECH_STACK.md` | Công nghệ, phiên bản, `requirements.txt`, cấu hình yt-dlp/Telethon | Agent |
| 5 | `SYSTEM_DESIGN.md` | Kiến trúc, state machine, SSE, concurrency, disk, Docker/systemd | Agent |
| 6 | `DATABASE_AND_API.md` | Schema SQLite, REST API, SSE event, wireframe UI | Agent |
| 7 | `UI_DESIGN_RULES.md` | **Quy tắc sinh giao diện:** màu, chữ, bố cục, thành phần, câu chữ tiếng Việt, test chống "giao diện AI/công nghiệp" | Agent |
| 8 | `DEPLOYMENT_AND_OPS.md` | Triển khai VPS, `.env`, Telegram, cookies, reverse proxy, vận hành | Người |
| 9 | `AGENTS.md` | Quy tắc vận hành cho AI Agent (**đặt ở root repo code**) | Agent |
| 10 | `EXECUTION_PROMPTS.md` | 7 prompt thực thi theo phase, copy-paste lần lượt | Người |

> Muốn chạy nhanh: đọc `CONTEXT.md` → mở `EXECUTION_PROMPTS.md` và làm theo "Bước 0".

## Nguồn sự thật (Source of Truth)

Khi hai file mâu thuẫn, ưu tiên theo thứ tự sau (file đứng trước thắng):

1. `DATABASE_AND_API.md` — tên bảng, cột, endpoint, payload, SSE event
2. `SRS.md` — mã lỗi (`error_code`), edge cases, ngưỡng NFR
3. `SYSTEM_DESIGN.md` — state machine, kiến trúc, cấu trúc thư mục runtime
4. `DEPLOYMENT_AND_OPS.md` — **danh sách biến môi trường (`.env`)**
5. `TECH_STACK.md` — phiên bản, thư viện
6. Các file còn lại

> **Ngoại lệ cho giao diện:** về *màu sắc, kiểu chữ, hình dạng, chuyển động và mọi câu chữ hiển thị cho người dùng*, `UI_DESIGN_RULES.md` thắng cả `DATABASE_AND_API.md` §7. Bố cục, ID phần tử, endpoint và payload vẫn theo `DATABASE_AND_API.md`.

## Từ điển hợp đồng chung (dùng nhất quán ở mọi file)

| Hạng mục | Giá trị |
|----------|---------|
| Tên dự án / repo | `yt-to-tg-archiver` |
| Package Python | `app` |
| Job status | `pending`, `downloading`, `uploading`, `done`, `failed` |
| Bảng SQLite | `jobs`, `sources`, `job_logs`, `app_state` |
| File DB | `data/archiver.db` |
| Telethon session | `data/archiver_bot.session` |
| Cookies | `data/cookies.txt` |
| Thư mục tạm | `tmp/job_<id>/` |
| Worker state | `idle`, `busy`, `cooldown`, `pausing`, `paused` |
| Pause reason | `USER`, `LOW_DISK`, `YOUTUBE_BLOCKED`, `COOKIES_EXPIRED`, `TELEGRAM_AUTH` |
| Cổng app | `8080` (bind `127.0.0.1` ở host, qua reverse proxy) |
| Concurrency | **1** (1 job tại một thời điểm, 1 uvicorn worker) |
| Giờ giấc | UTC, ISO-8601 `YYYY-MM-DDTHH:MM:SS.mmmZ` |
| Nguồn câu chữ UI | `app/ui_copy.py` (nhãn trạng thái, lý do tạm dừng, 18 mã lỗi thân thiện) |
| Màu UI | Chỉ dùng token trong `UI_DESIGN_RULES.md` §3 (`page`, `surface`, `ink`, `brand`, `status-*`...) |

## Cấu trúc thư mục bàn giao

```
yt-to-tg-archiver-docs/
├── README.md
├── CONTEXT.md
├── BUSINESS_ANALYSIS.md
├── SRS.md
├── TECH_STACK.md
├── SYSTEM_DESIGN.md
├── DATABASE_AND_API.md
├── UI_DESIGN_RULES.md
├── DEPLOYMENT_AND_OPS.md
├── AGENTS.md
└── EXECUTION_PROMPTS.md
```

## Lưu ý về phiên bản

Phiên bản thư viện trong tài liệu là **ràng buộc tối thiểu** (`>=`) tại thời điểm viết (12/2026). Agent phải chạy `pip install` rồi `pip freeze` để khóa phiên bản thực tế vào `requirements.lock` (xem `TECH_STACK.md`). **yt-dlp thay đổi theo tuần** — luôn dùng bản mới nhất khi build.
