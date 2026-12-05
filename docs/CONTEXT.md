# CONTEXT — Bối cảnh dự án YT-to-TG Archiver

## 1. Bài toán thực tế

Một kênh YouTube sắp **xóa toàn bộ video và đóng kênh**. Số video lớn (hàng trăm đến hàng nghìn), người dùng không kịp xem lại và không thể tải/upload thủ công từng cái.

**Mục tiêu:** một web app chạy trên VPS cá nhân, cho phép:

1. Dán hàng loạt link YouTube (hoặc link kênh/playlist).
2. Hệ thống tự tải **từng video một** về VPS.
3. Đẩy lên **Telegram Channel/Group cá nhân** (private) để lưu trữ miễn phí, xem trực tiếp (streaming) được.
4. **Xóa ngay file tạm** để giải phóng ổ cứng, rồi sang video kế tiếp.
5. Theo dõi tiến độ realtime và truy vết (message id/link Telegram) từng video.

Đây là công cụ **single-user** (một chủ sở hữu), chạy **một lần cho đợt di cư lớn** nhưng phải đủ bền để chạy nhiều ngày liên tục không cần canh.

## 2. Giới hạn hạ tầng (bắt buộc tuân thủ)

| Tài nguyên | Thực tế | Hệ quả thiết kế |
|------------|---------|-----------------|
| CPU | 1 vCPU, đang chia sẻ với 2 web app khác | Không re-encode; `nice 19` + `ionice idle`; giới hạn `cpus: 0.6` |
| RAM | 2GB tổng, ~1GB đã dùng → **~1GB trống** + 2GB swap | Container `mem_limit: 512m`; không Redis/Celery/Node; 1 process |
| Swap | 2GB | Chỉ là lưới an toàn. Mục tiêu RSS < 300MB để không chạm swap |
| Ổ cứng | Nhỏ, chỉ đủ chứa tạm **1 video** | Concurrency = 1; kiểm tra dung lượng trước khi tải; dọn tạm trong `finally` |
| Băng thông | Mỗi video tính 2 lần (tải + upload) | Chọn chất lượng vừa phải (720p mặc định); không tải thừa/lặp |
| Ổn định | Không được làm treo 2 web app đang chạy | Ngưỡng tự dừng khi ổ cứng/RAM thấp; ưu tiên thấp nhất cho CPU/IO |

### Ước lượng nhanh dung lượng
- Video 720p H.264 (`avc1`) thường ≈ **10–20 MB/phút** (≈ 0.6–1.2 GB/giờ video); 480p ≈ 5–10 MB/phút. Video 720p dài hơn ~2–3 giờ sẽ chạm trần 1.9GB và bị hạ xuống 480p.
- Merge `video + audio` bằng `ffmpeg -c copy` tạo file mới → **đỉnh dùng ổ cứng ≈ 2 × kích thước video** (2 stream rời + file ghép). Đây là lý do có công thức `need = est * 2.1 + DISK_SAFETY_MB` (xem `SYSTEM_DESIGN.md`).

## 3. Giả định kỹ thuật

| ID | Giả định | Nếu sai thì |
|----|----------|-------------|
| A1 | VPS Linux x86_64 (Ubuntu 22.04/24.04 hoặc Debian 12+), có Docker + Compose v2 | Dùng nhánh systemd (`SYSTEM_DESIGN.md` §9) |
| A2 | Có thể tạo Telegram Bot và thêm làm **admin** của channel lưu trữ | Không có phương án thay thế trong MVP |
| A3 | Bot qua MTProto (Telethon) upload được file tới ~2GB | Giới hạn thực dùng `MAX_FILE_SIZE_MB=1900` |
| A4 | IP VPS có thể bị YouTube chặn/đòi đăng nhập | Cần `cookies.txt` của **tài khoản Google phụ** + JS runtime cho yt-dlp |
| A5 | Video đều công khai/unlisted; một số cần cookies (age-restricted) | Video private/members-only của người khác: ngoài phạm vi |
| A6 | Kênh của chính chủ → hợp lệ về bản quyền nội dung | Người dùng tự chịu trách nhiệm tuân thủ ToS |
| A7 | Telegram channel **private**, không public hóa nội dung | Nếu public, cân nhắc rủi ro takedown |
| A8 | Mạng VPS ≥ 5 Mbps ổn định | Throughput thấp hơn → thời gian dài hơn, logic không đổi |
| A9 | yt-dlp cần **JS runtime ngoài** (Deno mặc định) + `yt-dlp-ejs` để hỗ trợ YouTube đầy đủ | Không có thì thiếu format → job lỗi `NO_COMPATIBLE_FORMAT` |

## 4. Nguyên tắc thiết kế xuyên suốt

1. **Đơn giản trước, tiết kiệm RAM trước.** Một process Python duy nhất (FastAPI + worker `asyncio`), SQLite, không broker.
2. **Tuần tự tuyệt đối:** `download → probe → upload → cleanup` rồi mới job tiếp theo.
3. **Không bao giờ re-encode.** Chỉ `-c copy`.
4. **Fail-safe:** mọi thất bại phải để lại hệ thống sạch (không file mồ côi) và job ở trạng thái rõ ràng (`pending` có hẹn giờ retry hoặc `failed` có `error_code`).
5. **Idempotent & resumable:** restart bất kỳ lúc nào cũng an toàn (xem Self-healing trong `SYSTEM_DESIGN.md`).
6. **Quan sát được:** mọi bước có log + SSE realtime.

## 5. Phạm vi

### MVP (bắt buộc làm)
- Nhập nhiều URL / URL channel / URL playlist; chuẩn hóa + chống trùng theo `youtube_video_id`.
- Hàng đợi SQLite, worker concurrency = 1, vòng đời `pending → downloading → uploading → done | failed`.
- Chọn format thông minh theo "bậc thang độ phân giải" và giới hạn dung lượng; ưu tiên H.264/AAC (`avc1` + `m4a`).
- Upload Telegram dạng `video` streamable, thumbnail/duration/width/height từ `ffprobe`, caption chuẩn.
- Xử lý `FloodWaitError`, retry có backoff, circuit breaker khi YouTube chặn.
- Tự phục hồi sau restart; dọn file tạm.
- Web UI quản trị (HTMX + Alpine + Tailwind CDN), SSE realtime, lọc/tìm kiếm/thống kê.
- Pause/Resume worker, Retry (1 / tất cả lỗi), Cancel, Xóa job.
- Đăng nhập session (mật khẩu hash scrypt), nạp/cập nhật `cookies.txt`.
- Docker Compose giới hạn tài nguyên (+ phương án systemd).

### Ngoài MVP (tương lai — **không làm trong các phase hiện tại**)
| Hạng mục | Ghi chú |
|----------|---------|
| Tách video > 1.9GB thành nhiều phần (`ffmpeg -c copy -f segment`) | MVP: đánh `failed` với `FILE_TOO_LARGE` |
| Tải phụ đề, mô tả, metadata `.info.json` lên Telegram | |
| Đa người dùng, phân quyền | MVP: 1 admin |
| Webhook/Telegram thông báo hoàn tất | |
| Tự cập nhật yt-dlp trong container qua UI | MVP: rebuild image (`make update-ytdlp`) |
| Scheduler theo khung giờ (chỉ chạy ban đêm) | Có thể dùng Pause/Resume thủ công + cron gọi API |
| Quét lại kênh định kỳ để lưu video mới | |
| Đánh dấu "đã xóa khỏi YouTube" | |

## 6. Rủi ro chính & biện pháp

| Rủi ro | Mức | Biện pháp |
|--------|-----|-----------|
| YouTube chặn IP/bot-check | Cao | Sleep ngẫu nhiên, cookies tài khoản phụ, backoff, circuit breaker → pause `YOUTUBE_BLOCKED` |
| Tràn ổ cứng làm hỏng app khác | Cao | `need` pre-check, `MIN_FREE_DISK_MB`, `DISK_HARD_STOP_MB`, cleanup trong `finally` |
| OOM / swap thrash | Trung bình | `mem_limit`, 1 process, không nạp file vào RAM, giới hạn SSE clients |
| Bot Telegram bị flood limit | Trung bình | Bắt `FloodWaitError`, sleep đúng giây, thông báo UI |
| yt-dlp lỗi do YouTube đổi cơ chế | Trung bình | Quy trình cập nhật yt-dlp hàng tuần (`DEPLOYMENT_AND_OPS.md`) |
| Mất file session/DB | Thấp | `data/` mount volume, script backup SQLite |
| Tài khoản Google phụ bị khóa | Trung bình | Dùng tài khoản phụ, không dùng tài khoản chính |

## 7. Định nghĩa "Hoàn thành dự án"

- Dán 20 URL thật → tất cả đạt `done`, mỗi video xem được (streaming) trong Telegram, caption đúng, `tmp/` rỗng, RSS app < 300MB, CPU trung bình của container < 60% một core.
- Restart VPS giữa lúc đang upload → sau khi lên lại, job tiếp tục và hoàn tất mà không cần can thiệp.
