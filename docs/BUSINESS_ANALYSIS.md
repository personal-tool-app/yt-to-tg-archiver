# BUSINESS_ANALYSIS — Phân tích nghiệp vụ

## 1. Chân dung người dùng

### Persona chính: "Minh — Chủ kênh đang di cư dữ liệu"
| Thuộc tính | Mô tả |
|------------|-------|
| Vai trò | Chủ kênh YouTube, đồng thời là admin duy nhất của hệ thống |
| Kỹ năng | Biết SSH, Docker cơ bản; không muốn debug code |
| Mục tiêu | Sao lưu toàn bộ video trước hạn chót, có thể xem lại trên Telegram |
| Nỗi đau | Quá nhiều video; tải tay tốn thời gian; sợ mất video khi xóa kênh |
| Hành vi | Dán danh sách, để máy chạy qua đêm, sáng vào kiểm tra lỗi và retry |
| Ràng buộc | VPS yếu, dùng chung với 2 app khác; ngại làm chúng chậm |

### Actor hệ thống
| Actor | Vai trò |
|-------|---------|
| Admin (người) | Nhập liệu, giám sát, thao tác hàng đợi, cấu hình cookies |
| Worker (nội bộ) | Lấy job `pending`, tải, upload, dọn dẹp |
| YouTube | Nguồn video (có thể chặn) |
| Telegram | Nơi lưu trữ (có `FloodWait`) |

## 2. User Stories

Ưu tiên: **P0** = bắt buộc MVP; **P1** = nên có trong MVP.

### Nhóm A — Nhập liệu
| ID | Là Admin, tôi muốn… | Để… | Ưu tiên |
|----|---------------------|-----|---------|
| US-01 | dán nhiều URL YouTube (mỗi dòng 1 link) | thêm hàng loạt vào hàng đợi | P0 |
| US-02 | dán URL channel hoặc playlist | hệ thống tự liệt kê toàn bộ video | P0 |
| US-03 | hệ thống tự chuẩn hóa URL (youtu.be, shorts, watch?v=…&t=…) | không bị trùng vì khác dạng link | P0 |
| US-04 | không bị thêm trùng video đã có | tránh tải/upload lặp, tiết kiệm băng thông | P0 |
| US-05 | thấy báo cáo sau khi thêm (đã thêm / trùng / không hợp lệ) | biết chính xác chuyện gì xảy ra | P0 |

### Nhóm B — Hàng đợi & trạng thái
| ID | Là Admin, tôi muốn… | Để… | Ưu tiên |
|----|---------------------|-----|---------|
| US-06 | xem danh sách job theo trạng thái, lọc, tìm theo tiêu đề/ID | tìm video cụ thể nhanh | P0 |
| US-07 | xem thống kê (tổng, chờ, đang chạy, xong, lỗi) | nắm tiến độ tổng thể | P0 |
| US-08 | Pause/Resume worker | nhường tài nguyên cho app khác khi cần | P0 |
| US-09 | Retry 1 job hoặc tất cả job lỗi | xử lý lỗi tạm thời nhanh | P0 |
| US-10 | Xóa job và Cancel job đang chạy | dọn hàng đợi, dừng video nhầm | P0 |
| US-11 | xem log lỗi/chi tiết của từng job | biết lý do thất bại | P1 |

### Nhóm C — Giám sát
| ID | Là Admin, tôi muốn… | Để… | Ưu tiên |
|----|---------------------|-----|---------|
| US-12 | thấy video đang xử lý với thanh % tải/upload và tốc độ | biết hệ thống còn sống | P0 |
| US-13 | thấy dung lượng ổ cứng còn trống realtime | tránh đầy ổ | P0 |
| US-14 | lưu và mở lại link tin nhắn Telegram của video đã xong | tra cứu nhanh | P0 |
| US-15 | thấy khi worker đang chờ `FloodWait` hoặc bị tự động pause kèm lý do | không lo hệ thống "treo" | P0 |

### Nhóm D — Cấu hình & bảo mật
| ID | Là Admin, tôi muốn… | Để… | Ưu tiên |
|----|---------------------|-----|---------|
| US-16 | đăng nhập bằng mật khẩu trước khi vào trang quản trị | không ai khác điều khiển được | P0 |
| US-17 | tải lên/cập nhật `cookies.txt` qua giao diện, thấy trạng thái cookies | vượt chặn YouTube khi cần | P0 |
| US-18 | hệ thống tự phục hồi sau khi VPS restart | không phải làm lại từ đầu | P0 |
| US-19 | giao diện nói bằng tiếng Việt dễ hiểu, khi có lỗi cho biết chuyện gì xảy ra và nên làm gì | không cần biết thuật ngữ kỹ thuật vẫn xử lý được | P0 |

## 3. Luồng người dùng (User Flows)

### Flow 1 — Thêm video hàng loạt (US-01..05)
```mermaid
flowchart TD
    A[Admin mở Dashboard] --> B[Dán N dòng vào ô nhập]
    B --> C[Bấm 'Thêm vào hàng đợi']
    C --> D{Phân loại từng dòng}
    D -->|URL video / ID 11 ký tự| E[Chuẩn hóa → youtube_video_id]
    D -->|URL channel / playlist| F[Tạo source 'resolving'<br/>extract --flat-playlist nền]
    D -->|Không nhận diện| G[Ghi vào invalid_lines]
    E --> H{ID đã tồn tại?}
    H -->|Có| I[Đếm duplicates]
    H -->|Không| J[INSERT job pending]
    F --> K[Mỗi video tìm thấy → lặp bước H]
    J --> L[Trả báo cáo added/duplicates/invalid]
    I --> L
    G --> L
    L --> M[UI hiển thị toast + bảng cập nhật qua SSE]
```

### Flow 2 — Xử lý một job (worker)
```mermaid
flowchart TD
    S[Lấy job pending cũ nhất<br/>đủ điều kiện next_attempt_at] --> A[Claim → downloading]
    A --> B[Lấy metadata + chọn format theo bậc thang]
    B -->|Quá lớn / không đủ ổ| X1[failed: FILE_TOO_LARGE / INSUFFICIENT_DISK]
    B --> C[Tải + merge -c copy]
    C -->|Lỗi YouTube| X2[Phân loại lỗi → retry backoff hoặc failed]
    C --> D[ffprobe + thumbnail]
    D --> E[Claim → uploading, Telethon send_file video]
    E -->|FloodWait| F[Sleep đúng giây → thử lại]
    F --> E
    E -->|Lỗi mạng| G[Retry nội bộ 3 lần]
    E --> H[Lưu telegram_message_id + link → done]
    X1 --> Z[finally: xóa tmp/job_id]
    X2 --> Z
    H --> Z
    Z --> N[Cooldown ngẫu nhiên → job kế tiếp]
```

### Flow 3 — Sáng hôm sau xử lý lỗi (US-09, 11, 17)
1. Admin mở Dashboard → thấy thẻ "Lỗi: 7".
2. Lọc `status=failed` → mở chi tiết từng job xem `error_code`.
3. Nếu `COOKIES_EXPIRED`/`BOT_DETECTED`: cập nhật `cookies.txt` ở Settings → bấm **Resume** → **Retry tất cả lỗi**.
4. Nếu `VIDEO_UNAVAILABLE`: bỏ qua/xóa job.

### Flow 4 — Worker tự pause (US-15)
Disk thấp / YouTube chặn liên tiếp / cookies hết hạn / Telegram từ chối bot → worker chuyển `paused` với `pause_reason` → banner đỏ trên UI → Admin khắc phục → bấm Resume.

## 4. Quy tắc nghiệp vụ

| ID | Quy tắc |
|----|---------|
| BR-01 | Định danh duy nhất của video là `youtube_video_id` (11 ký tự `[A-Za-z0-9_-]`). Không bao giờ có 2 job cùng ID |
| BR-02 | Video đã `done` không bao giờ bị tải lại (MVP không có "re-archive") |
| BR-03 | Chỉ 1 job ở `downloading` hoặc `uploading` tại một thời điểm |
| BR-04 | Thứ tự xử lý: `priority DESC, id ASC` (FIFO theo mặc định) |
| BR-05 | Ưu tiên chất lượng ≤ 720p; hạ bậc 480 → 360 → 240 nếu vượt `MAX_FILE_SIZE_MB` hoặc không đủ ổ cứng |
| BR-06 | File tạm luôn bị xóa sau mỗi job, bất kể kết quả |
| BR-07 | Lỗi không thể khắc phục (video private/đã xóa) → `failed` ngay, không retry |
| BR-08 | Lỗi tạm thời → retry tối đa `JOB_MAX_ATTEMPTS` lần với backoff mũ; hết lượt → `failed` |
| BR-09 | Retry thủ công đặt `attempts = 0` |
| BR-10 | Worker auto-pause khi lỗi cấu hình/hạ tầng (không phải lỗi của riêng 1 video) |

## 5. Tiêu chí nghiệm thu (Acceptance Criteria)

Định dạng Given / When / Then. Mỗi AC ánh xạ tới FR trong `SRS.md`.

### AC-A: Nhập liệu
- **AC-01 (US-01, FR-01)** Given ô nhập có 3 URL hợp lệ khác nhau, When bấm Thêm, Then 3 job `pending` được tạo và phản hồi `videos.added = 3`.
- **AC-02 (US-02, FR-02)** Given URL `https://www.youtube.com/@abc`, When bấm Thêm, Then tạo 1 `sources` có `status='resolving'`, sau đó chuyển `ready` và các video được thêm thành job `pending`; UI nhận SSE `source_update`.
- **AC-03 (US-03, FR-03)** Given `https://youtu.be/dQw4w9WgXcQ?t=10` và `https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLx`, When thêm, Then chỉ có **1** job với `youtube_video_id='dQw4w9WgXcQ'` và `url='https://www.youtube.com/watch?v=dQw4w9WgXcQ'`.
- **AC-04 (US-04, FR-04)** Given video ID đã tồn tại ở bất kỳ trạng thái, When thêm lại, Then không tạo job mới; `duplicates` tăng và `existing[]` trả về `{youtube_video_id, job_id, status}`.
- **AC-05 (US-05)** Given 5 dòng (2 hợp lệ mới, 1 trùng, 2 rác), When thêm, Then phản hồi `added=2, duplicates=1, invalid=2` và `invalid_lines` liệt kê 2 dòng rác.

### AC-B: Hàng đợi
- **AC-06 (US-06, FR-10)** Given 100 job nhiều trạng thái, When chọn lọc `failed` và gõ từ khóa, Then bảng chỉ hiện job `failed` có tiêu đề/ID khớp; phân trang theo `limit/offset`.
- **AC-07 (US-07, FR-11)** Stats cards khớp `SELECT status, COUNT(*)` và cập nhật trong ≤ 2 giây sau mỗi chuyển trạng thái (qua SSE).
- **AC-08 (US-08, FR-12)** Given worker đang `busy`, When bấm Pause, Then `state='pausing'` đến khi job hiện tại xong rồi `paused`; không job mới nào được claim; trạng thái bền qua restart.
- **AC-09 (US-09, FR-13)** Given job `failed`, When Retry, Then `status='pending'`, `attempts=0`, `error_code=NULL`, `error_message=NULL`, `next_attempt_at=NULL`; "Retry tất cả" áp dụng cho **mọi** job `failed` (kể cả `VIDEO_UNAVAILABLE` — Admin tự quyết định). Mọi job `failed` đều retry thủ công được.
- **AC-10 (US-10, FR-14)** Given job `uploading`, When Cancel, Then upload dừng ≤ 5 giây, file tạm bị xóa, job `failed` với `error_code='CANCELLED'`. Xóa job đang active qua `DELETE` trả `409 JOB_ACTIVE`.
- **AC-11 (US-11)** Chi tiết job hiển thị ≥ 20 dòng `job_logs` gần nhất, mới nhất trước.

### AC-C: Giám sát
- **AC-12 (US-12, FR-15)** Khi tải/upload, UI nhận `progress` ≥ 1 lần/giây (throttle), thanh % và tốc độ (MB/s) cập nhật mượt; không có sự kiện tiến độ khi worker idle.
- **AC-13 (US-13, FR-16)** Ô "Ổ cứng trống" cập nhật mỗi 5 giây qua event `system`, đổi sang màu đỏ khi `< MIN_FREE_DISK_MB`.
- **AC-14 (US-14, FR-17)** Job `done` luôn có `telegram_chat_id`, `telegram_message_id`, `telegram_link`; bấm vào link mở đúng tin nhắn.
- **AC-15 (US-15)** Trong lúc `FloodWait 120s`, UI hiển thị "Đang chờ Telegram 120s" với đồng hồ đếm ngược dựa trên `wait_until`; khi auto-pause, banner hiển thị `pause_reason` bằng tiếng Việt.

### AC-D: Cấu hình & bảo mật
- **AC-16 (US-16, FR-20)** Mọi route (trừ `/login`, `/healthz`) trả `401` (API) hoặc redirect `/login` (trang) nếu chưa đăng nhập; sai mật khẩu 5 lần/15 phút/IP → `429`.
- **AC-17 (US-17, FR-21)** Upload `cookies.txt` sai định dạng → `422 COOKIES_INVALID`; đúng → lưu `data/cookies.txt` quyền `0600`, UI hiển thị số cookie YouTube, ngày hết hạn sớm nhất, `updated_at`.
- **AC-18 (US-18, FR-30)** Kill -9 container giữa lúc `uploading`, khởi động lại → job về `pending` (không tăng `attempts`), `tmp/` rỗng, worker tiếp tục (nếu không bị pause) và job hoàn tất.

### AC-E: Tài nguyên (nghiệm thu phi chức năng)
- **AC-19** RSS tiến trình app ≤ 300MB (đỉnh ≤ 450MB khi extract YouTube); container không vượt `mem_limit: 512m`.
- **AC-20** Trong lúc xử lý, `docker stats` CPU trung bình ≤ 60% (giới hạn `cpus: 0.6`); không có `ffmpeg` nào dùng `libx264`/`-c:v` khác `copy`.
- **AC-21** Sau mỗi job: `ls tmp/` rỗng; `df` phục hồi về mức trước job (± 50MB).
- **AC-22** Không bao giờ có >1 job ở `downloading`/`uploading`: `SELECT COUNT(*) FROM jobs WHERE status IN ('downloading','uploading')` ≤ 1 trong mọi thời điểm.

### AC-F: Trải nghiệm giao diện
- **AC-23 (US-19, NFR-24)** Với mỗi mã lỗi trong `SRS.md` §4, modal chi tiết hiển thị tiêu đề thân thiện, một câu giải thích, một dòng "Nên làm" và (nếu có) nút hành động đúng; mã lỗi thô chỉ nằm trong mục gấp "Thông tin kỹ thuật". Banner tạm dừng hiển thị đúng tiêu đề/nội dung theo `pause_reason`.
- **AC-24 (NFR-24)** Quét tự động `app/templates/**`, `app/static/app.js`, `app/ui_copy.py` không còn: emoji, gradient, `backdrop-blur`, `uppercase`, `animate-*`, màu mặc định Tailwind, thuật ngữ kỹ thuật thô trong văn bản hiển thị, chữ nhỏ hơn 14px (xanh `test_ui_rules.py`, `test_ui_copy.py`).
- **AC-25 (US-19)** Truy cập được: dùng đủ chức năng chỉ bằng bàn phím; modal khóa tiêu điểm; không cuộn ngang ở 390px và ở zoom 200%; mọi cặp màu chữ đạt ≥ 4,5:1.

## 6. Ma trận truy vết

| User Story | FR | AC |
|-----------|----|----|
| US-01 | FR-01 | AC-01, AC-05 |
| US-02 | FR-02 | AC-02 |
| US-03 | FR-03 | AC-03 |
| US-04 | FR-04 | AC-04 |
| US-06 | FR-10 | AC-06 |
| US-07 | FR-11 | AC-07 |
| US-08 | FR-12 | AC-08 |
| US-09 | FR-13 | AC-09 |
| US-10 | FR-14 | AC-10 |
| US-12 | FR-15 | AC-12 |
| US-13 | FR-16 | AC-13 |
| US-14 | FR-17 | AC-14 |
| US-16 | FR-20 | AC-16 |
| US-17 | FR-21 | AC-17 |
| US-18 | FR-30 | AC-18 |
| US-19 | NFR-24 | AC-23, AC-24, AC-25 |
