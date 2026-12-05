# HUMAN_TODO (việc chỉ người làm được)

| # | Việc | Khi nào | Lệnh/Hướng dẫn | Liên quan |
|---|------|---------|-----------------|-----------|
| 1 | Điền `.env` (`TG_API_ID`, `TG_API_HASH`, `TG_BOT_TOKEN`, `TG_CHANNEL_ID`, `SESSION_SECRET`) | Trước khi chạy thật | `DEPLOYMENT_AND_OPS.md` §3–§5 (`openssl rand -hex 32`) | G3 |
| 2 | Tạo hash mật khẩu admin (`ADMIN_PASSWORD_HASH`) | Trước khi chạy thật | `python -m app.cli hash-password` | P4.1 |
| 3 | Chạy `verify-telegram` với token thật và kiểm tra bot là admin channel | Sau Phase 3 | `python -m app.cli verify-telegram` | P3.6 |
| 4 | Xuất `cookies.txt` từ tài khoản Google phụ (nếu cần vượt chặn/age-restricted) | Khi gặp `BOT_DETECTED`/`AGE_RESTRICTED` | `DEPLOYMENT_AND_OPS.md` §6 | P4.5 |
| 5 | Build & chạy Docker trên VPS Linux (hoặc bật Docker Desktop), kiểm tra `docker inspect`, `scripts/smoke_test.sh`, `scripts/measure.sh`, `ffmpeg`/`deno`/`cryptg` | Sau Phase 6–7 | `DEPLOYMENT_AND_OPS.md` §7 | P6.6, P7.4 |
| 6 | Test thật `1 → 3 → 20` video, thử `kill -9` container khi đang upload, và kiểm tra UI bằng mắt ở `1280px` / `390px` | Sau Phase 7 | `DEPLOYMENT_AND_OPS.md` §7, `UI_DESIGN_RULES.md` §10 | P5.8, P7.4 |
