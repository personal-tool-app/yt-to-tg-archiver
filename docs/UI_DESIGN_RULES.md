# UI_DESIGN_RULES — Bộ quy tắc sinh giao diện

Áp dụng cho **mọi** màn hình do AI Agent sinh ra (đăng nhập, dashboard, modal, drawer, toast, email/log hiển thị cho người dùng). Đọc trước khi bắt đầu Phase 5 và đọc lại khi sửa bất kỳ template nào.

**Phân quyền giữa các file:**
- *Bố cục, ID phần tử, endpoint, payload, event SSE* → theo `DATABASE_AND_API.md` §4–§7.
- *Màu sắc, kiểu chữ, khoảng cách, hình dạng, chuyển động, **toàn bộ câu chữ hiển thị*** → theo file này (**file này thắng** khi khác với nhãn/màu trong wireframe của `DATABASE_AND_API.md` §7).

## 1. Định hướng thiết kế

**Một câu:** *một người trợ lý chu đáo giữ kho video giúp bạn: nói tiếng người, cho thấy việc đang xảy ra, chỉ ra việc cần làm tiếp theo.*

Người dùng là một chủ kênh bình thường, không phải kỹ sư vận hành. Họ mở trang để trả lời đúng ba câu hỏi, theo thứ tự:
1. **Hệ thống có đang ổn không?** (đang chạy, đang nghỉ, hay đang dừng vì lý do gì)
2. **Đang làm video nào, tới đâu rồi?**
3. **Có gì cần mình làm không?** (lỗi, ổ cứng, đăng nhập YouTube)

Mọi quyết định giao diện phải giúp trả lời ba câu này nhanh hơn. Thứ gì không giúp → bỏ.

### Ba tính từ dẫn đường
| Tính từ | Nghĩa là | Không có nghĩa là |
|---------|----------|-------------------|
| **Dễ hiểu** | Gọi tên theo cách người dùng nghĩ ("video", "tạm dừng"), không theo cách hệ thống làm ("job", "worker") | Dài dòng, giải thích thừa |
| **Ấm áp** | Màu dịu, góc bo vừa phải, khoảng thở rộng, lời lẽ điềm đạm | Dễ thương quá đà, mascot, emoji, câu đùa |
| **Gọn** | Một việc chính nổi bật, phần còn lại lặng và có kỷ luật | Trống trơn, thiếu thông tin cần thiết |

## 2. Hai trục cần tránh

Người dùng yêu cầu rõ: **không "AI" quá, không "công nghiệp" quá.** Đây là danh sách cụ thể để Agent tự rà.

### 2.1 Dấu hiệu "giao diện do AI sinh" — KHÔNG dùng
| Nhóm | Cấm |
|------|-----|
| Màu | Gradient tím–xanh/indigo/violet làm nền hoặc điểm nhấn; chữ gradient; "glow"/phát sáng; nền kem ấm (~`#F4F1EA`) + chữ serif + màu đất nung; nền gần đen + một màu neon/xanh acid |
| Hình khối | Chia nội dung thành các thẻ bo tròn giống hệt nhau, **cùng một bán kính và cùng một bóng đổ** cho mọi thứ; kính mờ (glassmorphism); viền nhiều lớp |
| Chữ | Nhãn IN HOA tách chữ (tracking rộng) phía trên tiêu đề; nhấn đúng một từ trong tiêu đề bằng màu/in nghiêng; chuỗi meta nối bằng dấu chấm giữa (`A · B · C`); nhãn kiểu `TỪ — mảnh`; mũi tên `→` gắn cuối nút/liên kết; số thứ tự 01/02/03 trang trí |
| Trang trí | Emoji làm biểu tượng (✨🚀✅❌⚠️); minh họa vector "người đang cười"; badge "AI-powered"; thống kê giả để cho đẹp; "hero" to với một con số khổng lồ + nhãn nhỏ |
| Chuyển động | Mỗi khối trượt/mờ dần khi vào trang; thẻ nhấc lên khi rê chuột; chấm nhấp nháy/pulse khắp nơi; skeleton shimmer; hiệu ứng kết thúc kiểu confetti |
| Lời lẽ | "Chào mừng trở lại!", "Tuyệt vời!", "Rất tiếc…", "Oops", dấu chấm than, câu chào rỗng, lời quảng cáo |

### 2.2 Dấu hiệu "giao diện công nghiệp/kỹ thuật" — KHÔNG dùng
| Nhóm | Cấm |
|------|-----|
| Màu | Thanh đầu trang đen/xám đậm; palette xám–xám–xám mặc định của Tailwind; đèn LED đỏ/xanh làm tín hiệu duy nhất |
| Cấu trúc | Bảng 8–10 cột dày đặc; cột ID/trạng thái viết tắt; nhiều biểu đồ nhỏ; thanh cuộn ngang |
| Chữ | Phông monospace cho nhãn/số liệu thường ngày; chữ nhỏ dưới 14px; chữ xám nhạt trên nền xám; viết tắt (`ETA`, `bps`, `src`) |
| Từ ngữ | `job`, `worker`, `queue`, `pipeline`, `payload`, `retry`, `cooldown`, `flood wait`, mã lỗi in thô (`BOT_DETECTED`) ở nơi người dùng thấy đầu tiên; thông báo kiểu log ("Job #42 transitioned to FAILED") |
| Giọng điệu | "SYSTEM STATUS: NOMINAL", giọng bảng điều khiển/terminal |

### 2.3 Cái cần giữ lại để vẫn **hữu ích**
- Thông tin kỹ thuật không bị xóa, chỉ **được gấp lại** (§6.9 "Thông tin kỹ thuật" và "Nhật ký").
- Số liệu chính xác (phần trăm, dung lượng, tốc độ) vẫn có, chỉ trình bày bằng ngôn ngữ thường.

## 3. Design tokens

### 3.1 Màu (đã kiểm tra tương phản WCAG)

| Token Tailwind | Hex | Vai trò |
|----------------|-----|---------|
| `page` | `#F4F7F6` | Nền trang (trắng pha chút xanh lá rất nhạt, sáng và sạch, không kem) |
| `surface` | `#FFFFFF` | Nền thẻ, modal, hàng danh sách |
| `ink` | `#1F2B2D` | Chữ chính (xanh than rất đậm, không dùng đen thuần) |
| `muted` | `#5A6B6E` | Chữ phụ |
| `line` | `#DAE3E1` | Đường kẻ phân cách (trang trí) |
| `edge` | `#789090` | Viền ô nhập/nút phụ (cần ≥ 3:1) |
| `brand` / `brand-dark` / `brand-soft` | `#13766F` / `#0E5D57` / `#E0F1EE` | Hành động chính, liên kết, tiến độ; hover; nền nhấn nhẹ |
| `danger` / `danger-dark` | `#B3382A` / `#8F2C20` | Nút phá hủy (xóa) |
| `attention-bg` / `-edge` / `-ink` | `#FFF3DC` / `#F0D9A6` / `#6B4700` | Banner "cần bạn xem" (tạm dừng, ổ cứng thấp) |

**Màu trạng thái video** (chữ + nền chip, luôn kèm biểu tượng và chữ, không chỉ dựa vào màu):

| Trạng thái | Nền | Chữ | Biểu tượng |
|------------|-----|-----|------------|
| `pending` | `#ECEFEF` | `#4D5A5C` | đồng hồ |
| `downloading` | `#E3EEF8` | `#1F5C93` | mũi tên xuống |
| `uploading` | `#FBEFD2` | `#7A5200` | máy bay giấy |
| `done` | `#E0F2E4` | `#25693A` | dấu tích |
| `failed` | `#FBE4DF` | `#A23220` | tam giác cảnh báo |

**Tương phản đã tính:** chữ chính/nền 13,5:1; chữ phụ/nền trang 5,18:1; trắng/`brand` 5,46:1; chữ chip/nền chip từ 5,69 đến 6,19:1; banner 7,56:1; `edge`/trắng 3,39:1. Không đổi màu nếu chưa tính lại (script mẫu trong test §9.4).

**Quy tắc dùng màu:** `brand` chỉ dành cho **hành động chính** và tiến độ; mỗi màn hình tối đa **một** nút `brand` đặc. `attention` chỉ xuất hiện khi thật sự cần người dùng chú ý. Không dùng bảng màu mặc định của Tailwind (xem §9.4).

### 3.2 Cấu hình Tailwind (đặt trong `base.html`, trước khi script tailwind chạy xong)
```html
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@400;500;600;700&display=swap" rel="stylesheet">
<script src="https://cdn.tailwindcss.com/3.4.17"></script>
<script>
tailwind.config = { theme: { extend: {
  colors: {
    page: '#F4F7F6', surface: '#FFFFFF', ink: '#1F2B2D', muted: '#5A6B6E', line: '#DAE3E1', edge: '#789090',
    brand: { DEFAULT: '#13766F', dark: '#0E5D57', soft: '#E0F1EE' },
    danger: { DEFAULT: '#B3382A', dark: '#8F2C20' },
    attention: { bg: '#FFF3DC', edge: '#F0D9A6', ink: '#6B4700' },
    status: {
      pending:     { bg: '#ECEFEF', ink: '#4D5A5C' },
      downloading: { bg: '#E3EEF8', ink: '#1F5C93' },
      uploading:   { bg: '#FBEFD2', ink: '#7A5200' },
      done:        { bg: '#E0F2E4', ink: '#25693A' },
      failed:      { bg: '#FBE4DF', ink: '#A23220' },
    },
  },
  fontFamily: {
    sans: ['"Be Vietnam Pro"', 'system-ui', '"Segoe UI"', 'Roboto', 'sans-serif'],
    mono: ['ui-monospace', 'SFMono-Regular', 'Menlo', 'Consolas', 'monospace'],
  },
  borderRadius: { card: '16px', control: '12px', thumb: '10px' },
  boxShadow: { float: '0 8px 24px rgba(31,43,45,0.14)' },
}}}
</script>
<style>
  body { font-variant-numeric: tabular-nums; }
  .htmx-request { opacity: .65; transition: opacity 150ms; }
  @media (prefers-reduced-motion: reduce) { * { transition: none !important; animation: none !important; scroll-behavior: auto !important; } }
</style>
```
Lớp tiện ích dùng: `bg-page`, `bg-surface`, `text-ink`, `text-muted`, `border-line`, `border-edge`, `bg-brand`, `bg-status-done-bg text-status-done-ink`, `rounded-card`, `rounded-control`, `shadow-float`…

### 3.3 Chữ
- **Phông duy nhất: Be Vietnam Pro** (thiết kế cho tiếng Việt, dấu thanh rõ, đọc tốt cỡ nhỏ). Dự phòng `system-ui`. Phông mono **chỉ** trong khối "Thông tin kỹ thuật" và "Nhật ký".
- Chỉ dùng độ đậm 400, 500, 600, 700. Chữ thường theo kiểu câu (sentence case); **không** IN HOA, không `tracking-wide` trở lên.

| Vai trò | Cỡ / dòng | Đậm | Lớp gợi ý |
|---------|-----------|-----|-----------|
| Tên trang (thương hiệu) | 20px / 28px | 600 | `text-xl font-semibold` |
| Tiêu đề thẻ | 18px / 26px | 600 | `text-lg font-semibold` |
| Nội dung | 16px / 26px | 400 | `text-base` |
| Phụ | 14px / 22px | 400 | `text-sm text-muted` |
| Số lớn của thẻ "Đang xử lý" | 28px / 32px | 700 | `text-[28px] font-bold` |

Cỡ chữ **không nhỏ hơn 14px** ở bất cứ đâu. Đoạn văn dài tối đa ~70 ký tự mỗi dòng (`max-w-prose`). Số dùng `tabular-nums` để không nhảy khi cập nhật.

### 3.4 Khoảng cách, hình dạng, độ nổi
- Nhịp 4px. Khoảng cách giữa các khối chính 24px (mobile 16px); đệm trong thẻ 24px (mobile 16px); đệm hàng danh sách 16px.
- **Bo góc theo vai trò (không dùng một bán kính cho mọi thứ):** thẻ/modal `rounded-card` (16), ô nhập và nút `rounded-control` (12), ảnh bìa `rounded-thumb` (10), chip trạng thái và thanh tiến độ `rounded-full`, banner `rounded-control`.
- **Độ nổi:** thẻ thường **không có bóng**: chỉ viền `border border-line` trên nền `surface`. Chỉ modal, drawer, menu thả và toast dùng `shadow-float`. Cấm `shadow-xl`, `shadow-2xl`, `drop-shadow`.
- Một điểm nhấn duy nhất: thẻ **"Đang xử lý"** (nền `brand-soft`, số phần trăm lớn). Mọi thứ khác phải *lặng hơn* nó.

### 3.5 Biểu tượng
- Dùng **SVG inline** nét đơn (stroke 1.75, 20×20, `currentColor`), khai báo trong macro Jinja `partials/macros.html` (`icon(name)`); không thêm thư viện biểu tượng, không emoji.
- Bộ biểu tượng cho phép (tối đa 14): `clock`, `arrow-down`, `send`, `check`, `alert`, `pause`, `play`, `x`, `refresh`, `trash`, `external`, `search`, `key`, `chevron`, `info`.
- Biểu tượng luôn đi kèm chữ (trừ nút đóng `x` có `aria-label`).

### 3.6 Chuyển động
Chỉ chuyển động **trả lời hành động của người dùng** hoặc **cho thấy tiến độ thật**:
- Thanh tiến độ: `transition: width 300ms ease-out`.
- Modal/drawer/toast: mờ dần 150ms, modal thêm co từ 98% lên 100%.
- Mở/gập mục chi tiết: 150ms.
- Cấm: hiệu ứng vào trang theo từng khối, hover nâng thẻ, `animate-*` của Tailwind (kể cả `spin`), skeleton shimmer, parallax. Trạng thái đang tải bằng chữ ("Đang tải…") và `htmx-request` giảm độ đục. `prefers-reduced-motion` tắt hết.

## 4. Bố cục

- **Một cột**, căn **trái**, rộng tối đa `max-w-5xl` (1024px), canh giữa trang, đệm ngang 16px (mobile) / 24px (desktop).
- Thứ tự dọc cố định: **Đầu trang → (Banner nếu có) → Đang xử lý → Thêm video → Danh sách video**.
- Breakpoint: dưới 640px = điện thoại (mọi thứ xếp dọc, hàng danh sách dạng thẻ nhỏ); 640–1023px = máy tính bảng; từ 1024px = máy tính.
- Không thanh bên, không nhiều cột nội dung chính, không cuộn ngang.

### 4.1 Wireframe dashboard (máy tính)
```
+-----------------------------------------------------------------------------+
| Kho lưu video                                                               |
| Đang xử lý  [ Tạm dừng ]       Ổ cứng còn 5,0 GB      Phiên YouTube  Thoát  |
+-----------------------------------------------------------------------------+
| (Banner, chỉ khi cần)                                                       |
| Đã tạm dừng vì YouTube đang chặn lượt tải                     [ Tiếp tục ]  |
| Có 3 video liên tiếp bị chặn. Hãy cập nhật phiên đăng nhập YouTube...       |
+-----------------------------------------------------------------------------+
| Đang xử lý                                    (nền brand-soft, điểm nhấn)   |
| +--------+  Minecraft survival #12                                          |
| | ảnh bìa|  Kênh của tôi, dài 30 phút                                       |
| +--------+                                                                  |
|            Đã tải về     Đang gửi lên Telegram                              |
|            [==============--------]  58%                                    |
|            3,1 MB/s, còn khoảng 1 phút 20 giây         [ Dừng video này ]   |
+-----------------------------------------------------------------------------+
| Thêm video                                                                  |
| +-------------------------------------------------------------------------+ |
| | Dán link video, kênh hoặc danh sách phát, mỗi dòng một link             | |
| +-------------------------------------------------------------------------+ |
| Với kênh, lấy cả:  [x] Video  [x] Shorts  [x] Phát trực tiếp đã kết thúc   |
|                                              [ Thêm vào danh sách ]         |
+-----------------------------------------------------------------------------+
| Danh sách video                                                             |
| [Tất cả 1.280] [Đang chờ 1.100] [Đã xong 172] [Gặp lỗi 7]   [Tìm video...]  |
| Còn 7 video gặp lỗi.                         [ Thử lại tất cả video lỗi ]   |
|-----------------------------------------------------------------------------|
| +----+  Hướng dẫn làm bánh mì                       Đã lưu                   |
| |ảnh |  Kênh của tôi, dài 12 phút, đăng 14/03/2021   [ Mở trên Telegram ]    |
| +----+                                                                      |
|-----------------------------------------------------------------------------|
| +----+  Video riêng tư                              Gặp lỗi                  |
| |ảnh |  Video không còn xem được                     [ Thử lại ]  Chi tiết    |
| +----+                                                                      |
|-----------------------------------------------------------------------------|
| Hiển thị 1 đến 50 trong 1.280 video              [ Trang trước ][ Trang sau ]|
+-----------------------------------------------------------------------------+
```

### 4.2 Điện thoại
Đầu trang gọn còn thương hiệu + chip trạng thái + nút menu (Alpine dropdown chứa Tạm dừng/Tiếp tục, Phiên YouTube, Thoát). Chỉ số ổ cứng nằm dưới đầu trang. Thẻ "Đang xử lý": ảnh bìa trên cùng (16:9, rộng hết thẻ), nội dung bên dưới, nút "Dừng video này" rộng hết hàng. Hàng danh sách: ảnh bìa nhỏ bên trái, chữ bên phải, hành động xuống dòng dưới.

## 5. Thành phần

### 5.1 Đầu trang
Nền `surface`, viền dưới `line` (không đen, không bóng). Bên trái tên trang **"Kho lưu video"** (`text-xl font-semibold`). Bên phải:
1. **Trạng thái** dạng chip + nút: `Đang xử lý` + [Tạm dừng] / `Đã tạm dừng` + [Tiếp tục]. Chip dùng nhãn ở §7.3.
2. **Ổ cứng:** "Ổ cứng còn 5,0 GB" kèm thanh mảnh 4px (phần *đã dùng*). Khi `disk_free < MIN_FREE_DISK_MB`: chữ và thanh chuyển sang `attention-ink` và đổi câu thành "Ổ cứng sắp đầy, còn 0,8 GB".
3. Liên kết văn bản "Phiên YouTube" (mở drawer §5.9) và "Thoát". Không thêm mục khác.

### 5.2 Banner "cần bạn xem"
Chỉ hiện khi worker tự dừng (`pause_reason ≠ USER`) hoặc ổ cứng thấp. Nền `attention-bg`, viền `attention-edge`, chữ `attention-ink`, biểu tượng `alert`, bo `rounded-control`. Cấu trúc: **tiêu đề một dòng** (việc gì đã xảy ra) + **một đoạn ngắn** (vì sao, nên làm gì) + **một nút** hành động (Tiếp tục hoặc Mở phiên YouTube). `role="alert"`. Nội dung lấy từ `PAUSE_REASON_COPY` (§7.4). Không bao giờ hiện hai banner cùng lúc: chọn cái quan trọng nhất.

### 5.3 Thẻ "Đang xử lý" (điểm nhấn)
- Nền `brand-soft`, viền `border border-line`, `rounded-card`, đệm 24px.
- Trái: ảnh bìa 16:9 (§5.4). Phải: tiêu đề video (tối đa 2 dòng), một dòng phụ "Kênh X, dài 30 phút".
- **Hai bước thật sự là một chuỗi**, hiển thị bằng hai nhãn: "Tải về" và "Gửi lên Telegram"; bước hiện tại in đậm kèm biểu tượng, bước xong có dấu tích, bước chưa tới màu `muted`. Không đánh số.
- Dưới: thanh tiến độ (cao 10px, nền `line`, phần đầy `brand`, `role="progressbar"` + `aria-valuenow`), phần trăm cỡ 28px bên cạnh, rồi dòng phụ "3,1 MB/s, còn khoảng 1 phút 20 giây".
- Các giai đoạn phụ (`phase_detail`) thay dòng phụ bằng chữ thường (nhãn ở §7.3), ví dụ "Telegram yêu cầu chờ 118 giây" kèm đếm ngược.
- Nút duy nhất: **"Dừng video này"** (nút phụ, không đỏ).
- **Khi rảnh:** thẻ giữ nguyên khung nhưng nền `surface`, tiêu đề "Chưa có video nào đang xử lý", dòng phụ "Video kế tiếp: {tiêu đề}" hoặc "Danh sách chờ đang trống". Không để khoảng trống.

### 5.4 Ảnh bìa
- Ưu tiên `https://i.ytimg.com/vi/<youtube_video_id>/mqdefault.jpg` tải **bởi trình duyệt** (máy chủ không tải, không lưu). `loading="lazy"`, `referrerpolicy="no-referrer"`, `alt=""` (trang trí), kích thước cố định để không nhảy bố cục.
- Lỗi tải (video đã bị xóa khỏi YouTube): `onerror` ẩn ảnh và hiện khung `bg-brand-soft` với biểu tượng `send`/`arrow-down` tùy trạng thái. Không để biểu tượng ảnh vỡ.

### 5.5 Ô thêm video
- Thẻ trắng, tiêu đề "Thêm video". `textarea` 4 dòng, `rounded-control`, viền `edge`, placeholder: *"Dán link video, kênh hoặc danh sách phát, mỗi dòng một link"*.
- Dòng gợi ý dưới ô (`text-sm text-muted`): "Ví dụ: youtube.com/watch?v=… hoặc youtube.com/@tenkenh. Video đã có trong danh sách sẽ tự được bỏ qua."
- Lựa chọn kênh: nhãn "Với kênh, lấy cả:" + ba checkbox ("Video", "Shorts", "Phát trực tiếp đã kết thúc") tương ứng `channel_tabs` = `videos`, `shorts`, `streams`.
- Một nút `brand` đặc: **"Thêm vào danh sách"** (khóa và đổi chữ "Đang thêm…" khi gửi).
- Sau khi gửi: toast (§5.8). Nếu có kênh/danh sách phát đang lấy: dòng trạng thái ngay dưới nút: "Đang lấy danh sách video của kênh, đã tìm thấy 240 video" (từ `source_update`).

### 5.6 Bộ lọc & tóm tắt
Một hàng **chip lọc** thay cho 5 thẻ thống kê: "Tất cả 1.280", "Đang chờ 1.100", "Đã xong 172", "Gặp lỗi 7" (số theo `/api/stats`, định dạng `vi-VN`). Chip được chọn: nền `brand-soft`, chữ `brand-dark`, viền `brand`. Video đang xử lý hiện ở thẻ §5.3 và vẫn nằm đầu danh sách ở mục "Tất cả".
Ô tìm: placeholder "Tìm theo tiêu đề hoặc mã video", có biểu tượng `search`, `hx-trigger="input changed delay:400ms"`.
Dòng tổng kết dưới chip: nếu có lỗi: "Còn 7 video gặp lỗi." + nút **"Thử lại tất cả video lỗi"**; nếu không: "Đã lưu 172 video, tổng dung lượng 50 GB, dài khoảng 83 giờ."

### 5.7 Hàng video (thay cho bảng nhiều cột)
Mỗi hàng là một khối ngang, ngăn bằng `border-line` (không thẻ bo từng hàng, không bóng). Tối đa **4 thông tin** mỗi hàng:
1. Ảnh bìa nhỏ (96×54, `rounded-thumb`).
2. **Tiêu đề** (tối đa 2 dòng, `font-medium`) và một dòng phụ viết thành câu: "Kênh X, dài 12 phút, đăng 14/03/2021". Nếu chưa có metadata (video mới thêm): tiêu đề là "Video {youtube_video_id}" và dòng phụ "Chưa lấy thông tin".
3. **Chip trạng thái** (§3.1) và một câu ngắn bên dưới khi cần: đang chờ thử lại → "Sẽ thử lại lúc 14:32"; lỗi → tiêu đề lỗi thân thiện (§7.5); đang chạy → "58%".
4. **Hành động** theo trạng thái:

| Trạng thái | Hành động hiển thị |
|------------|--------------------|
| `pending` | "Xóa khỏi danh sách" (nút chữ) |
| `downloading`/`uploading` | "Dừng video này" |
| `done` | "Mở trên Telegram" (nút phụ có biểu tượng `external`) |
| `failed` | "Thử lại" (nút phụ), "Chi tiết" (nút chữ); "Xóa khỏi danh sách" nằm trong chi tiết |

Bấm vào tiêu đề mở modal chi tiết. Mã video, `youtube_video_id`, ID nội bộ **không** hiện ở hàng.
Phân trang: dòng "Hiển thị 1 đến 50 trong 1.280 video" + "Trang trước" / "Trang sau" (nút phụ).

### 5.8 Nút, hộp thoại, thông báo
**Nút** (cao tối thiểu 44px, `rounded-control`, chữ 16px/500, không IN HOA, không mũi tên cuối):
| Loại | Kiểu | Dùng cho |
|------|------|----------|
| Chính | nền `brand`, chữ trắng, hover `brand-dark` | "Thêm vào danh sách", "Tiếp tục", "Cập nhật" (tối đa 1 mỗi màn hình) |
| Phụ | nền `surface`, viền `edge`, chữ `ink` | "Thử lại", "Dừng video này", "Mở trên Telegram" |
| Chữ | không viền, chữ `brand-dark`, gạch chân khi hover/focus | "Chi tiết", "Xóa khỏi danh sách" |
| Nguy hiểm | nền `danger`, chữ trắng | Chỉ trong hộp xác nhận xóa hàng loạt |
Trạng thái `disabled`: chữ `muted`, nền `line`, `cursor-not-allowed`, kèm lý do ở `title`/dòng phụ.

**Hộp xác nhận** (modal Alpine, **không** dùng `window.confirm`): tiêu đề là câu hỏi cụ thể, thân nêu hậu quả, hai nút mang tên hành động. Ví dụ: tiêu đề "Xóa 12 video đã xong khỏi danh sách?", thân "Chỉ xóa bản ghi trong danh sách này. Video trên Telegram vẫn còn nguyên.", nút "Xóa khỏi danh sách" (nguy hiểm) và "Giữ lại" (phụ). Phím `Esc` đóng; tiêu điểm vào nút an toàn.

**Toast:** góc dưới trái (trên điện thoại: dưới cùng, rộng hết), `surface` + viền `line` + `shadow-float`, `rounded-control`, tự tắt sau 5 giây (lỗi: ở lại đến khi đóng), tối đa 3 cái, `role="status"` (lỗi dùng `role="alert"`). Một hành động = **một** toast; tên hành động giống tên nút: bấm "Thêm vào danh sách" → "Đã thêm 5 video vào danh sách."

### 5.9 Modal chi tiết video & drawer phiên đăng nhập
**Modal chi tiết (`/ui/jobs/{id}`)** theo thứ tự:
1. Tiêu đề video, chip trạng thái, ảnh bìa.
2. Nếu lỗi: **khối giải thích** gồm tiêu đề lỗi, một đoạn nói chuyện gì xảy ra, một dòng "Nên làm" và nút hành động tương ứng (§7.5).
3. Nếu xong: nút "Mở trên Telegram" và câu "Đã lưu vào Telegram lúc 14:05, dung lượng 411 MB, chất lượng 720p."
4. Mục gấp **"Thông tin kỹ thuật"**: mã lỗi, `youtube_video_id`, định dạng đã chọn, dung lượng ước tính, số lần đã thử (`attempts`/`max_attempts`). Dùng `font-mono` ở đây.
5. Mục gấp **"Nhật ký"**: tối đa 50 dòng mới nhất, `font-mono`, `text-sm`, cuộn dọc trong khung `max-h-64`.
6. Chân modal: "Thử lại" (nếu `failed`), "Xóa khỏi danh sách", "Đóng".
Modal: `role="dialog" aria-modal="true" aria-labelledby`, khóa tiêu điểm bên trong, `Esc` đóng, trả tiêu điểm về phần tử đã mở nó.

**Drawer "Phiên đăng nhập YouTube"** (trượt từ phải, rộng 420px; điện thoại: toàn màn hình):
- Giải thích 2 câu: "Giúp tải video mà YouTube yêu cầu đăng nhập và giảm bị chặn. Nên dùng tài khoản Google phụ, không dùng tài khoản chính."
- Trạng thái: có → "Đã có phiên đăng nhập (24 cookie YouTube). Cập nhật lúc 14:05 hôm nay. Hết hạn sớm nhất: 10/01/2027." ; chưa có → "Chưa có phiên đăng nhập. Vẫn tải được phần lớn video công khai."; hết hạn → chip lỗi + "Phiên đăng nhập đã hết hạn."
- Điều khiển: nút phụ "Chọn tệp cookies.txt" (hiện tên tệp đã chọn), nút chính "Cập nhật", nút chữ "Xóa phiên đăng nhập" (có xác nhận).
- Mục gấp "Cách lấy tệp cookies.txt" tóm tắt 5 bước của `DEPLOYMENT_AND_OPS.md` §6 bằng ngôn ngữ thường.

### 5.10 Trang đăng nhập
Một thẻ hẹp (`max-w-sm`) **căn trái trong cột giữa** (không hero, không minh họa). Tiêu đề "Đăng nhập", dòng phụ "Quản lý kho lưu video của bạn." Nhãn nằm **trên** ô nhập ("Tên đăng nhập", "Mật khẩu"). Nút chính "Đăng nhập". Lỗi hiện trong khối `danger` nhạt phía trên nút, `role="alert"`:
- Sai thông tin: "Tên đăng nhập hoặc mật khẩu chưa đúng."
- Bị khóa: "Đăng nhập sai quá nhiều lần. Thử lại sau {n} phút."

### 5.11 Trạng thái rỗng, đang tải, mất kết nối
| Tình huống | Câu chữ (không biểu tượng minh họa, chỉ chữ + biểu tượng nhỏ) |
|-----------|----------------------------------------------------------------|
| Danh sách trống hoàn toàn | "Danh sách đang trống. Dán link video, kênh hoặc danh sách phát vào ô phía trên để bắt đầu." |
| Lọc/tìm không có kết quả | "Không có video nào khớp. Thử bỏ bộ lọc hoặc đổi từ khóa." |
| Lọc "Gặp lỗi" trống | "Không có video nào gặp lỗi." |
| Đang tải bảng | "Đang tải danh sách…" (chữ `muted`) |
| Mất kết nối cập nhật trực tiếp | Dòng nhỏ dưới đầu trang: "Mất kết nối với máy chủ, đang thử nối lại…"; khi nối lại tự biến mất, không toast |

## 6. Quy tắc tương tác
1. **Một việc chính mỗi màn hình**; hành động phụ ở mức thấp hơn.
2. **Hành động nguy hiểm cần xác nhận**, nhưng chỉ khi không hoàn tác được (xóa hàng loạt, xóa phiên đăng nhập). "Thử lại", "Tạm dừng", "Dừng video này" **không** hỏi lại.
3. **Phản hồi tức thì:** bấm nút → nút đổi trạng thái trong ≤100ms; kết quả ghi bằng toast; danh sách tự làm mới nhờ SSE (không bắt F5).
4. **Không làm nhảy bố cục:** ảnh bìa/chip/thanh tiến độ có kích thước cố định; làm mới bảng giữ vị trí cuộn.
5. **Giữ nguyên tên hành động** xuyên suốt: nút, hộp thoại, toast và nhật ký dùng cùng một động từ (§7.2).
6. **Không bắt người dùng đoán:** mọi nút bị khóa đều giải thích lý do bằng một dòng chữ.
7. **Mặc định an toàn:** tab kênh mặc định chọn cả ba; "Tạm dừng" là graceful, nói rõ "Sẽ dừng sau video này".

## 7. Giọng văn & câu chữ (tiếng Việt)

### 7.1 Quy tắc
- Giọng **điềm đạm, rõ ràng, trực tiếp**; câu ngắn, động từ chủ động, **viết kiểu câu** (chỉ hoa chữ đầu câu và tên riêng).
- Hệ thống **không xưng hô** (không "tôi", "mình"); gọi người dùng là "bạn" rất tiết kiệm, ưu tiên câu mệnh lệnh ngắn ("Cập nhật phiên đăng nhập rồi thử lại").
- **Không xin lỗi, không đổ lỗi, không dấu chấm than**, không "Oops", "Rất tiếc", "Tuyệt vời".
- **Lỗi = chuyện gì đã xảy ra + vì sao (nếu biết) + nên làm gì.** Không bao giờ chỉ in mã lỗi hay trích log thô.
- Gọi tên theo cái người dùng thấy: "video", "danh sách", "tạm dừng", "gửi lên Telegram".
- Không viết tắt kỹ thuật ở mặt người dùng (không `ETA`, `bps`, `src`). Số liệu dùng đơn vị thường: "MB/s", "GB", "phút".
- Không nối thông tin bằng dấu chấm giữa (`·`), không dấu gạch ngang cách hai bên (` — `), không mũi tên `→` ở nút/liên kết; dùng dấu phẩy hoặc ngắt thành câu.
- Mỗi dòng chữ làm **đúng một việc**.

### 7.2 Từ vựng (kỹ thuật → người dùng)
| Trong code | Hiển thị |
|-----------|----------|
| job | video |
| queue / enqueue | danh sách / "Thêm vào danh sách" |
| worker | (không nhắc tên) "hệ thống"; trạng thái: "Đang xử lý", "Đã tạm dừng" |
| pause / resume | "Tạm dừng" / "Tiếp tục" |
| retry / retry all failed | "Thử lại" / "Thử lại tất cả video lỗi" |
| cancel | "Dừng video này" |
| delete | "Xóa khỏi danh sách" (**không** xóa video trên Telegram, luôn nói rõ khi xác nhận) |
| cookies | "Phiên đăng nhập YouTube" (nhắc "cookies.txt" khi nói về tệp) |
| source / channel / playlist | "kênh", "danh sách phát" |
| telegram_link | "Mở trên Telegram" |
| FloodWait | "Telegram yêu cầu chờ {n} giây" |
| cooldown | "Nghỉ giữa hai video" |
| attempts | "Số lần đã thử" |

### 7.3 Nhãn trạng thái
| Khóa | Nhãn |
|------|------|
| `pending` | Đang chờ |
| `downloading` | Đang tải về |
| `uploading` | Đang gửi lên Telegram |
| `done` | Đã lưu |
| `failed` | Gặp lỗi |
| Worker `idle` | Đang rảnh |
| Worker `busy` | Đang xử lý |
| Worker `cooldown` | Nghỉ giữa hai video |
| Worker `pausing` | Sẽ dừng sau video này |
| Worker `paused` | Đã tạm dừng |
| `phase_detail=extracting` | Đang đọc thông tin video |
| `merging` | Đang ghép hình và tiếng |
| `probing` | Đang kiểm tra tệp |
| `thumbnail` | Đang tạo ảnh bìa |
| `flood_wait` | Telegram yêu cầu chờ {n} giây |
| Chip "pending có hẹn" (`next_attempt_at`) | Sẽ thử lại lúc {HH:mm} |

### 7.4 Lý do tạm dừng (banner)
| `pause_reason` | Tiêu đề | Nội dung | Nút |
|----------------|---------|----------|-----|
| `USER` | Đã tạm dừng | Hệ thống sẽ không lấy video mới cho đến khi bạn bấm Tiếp tục. | Tiếp tục |
| `LOW_DISK` | Đã tạm dừng vì ổ cứng sắp đầy | Ổ cứng còn {free}, thấp hơn mức an toàn {min}. Giải phóng dung lượng rồi bấm Tiếp tục. | Tiếp tục |
| `YOUTUBE_BLOCKED` | Đã tạm dừng vì YouTube đang chặn lượt tải | Có {n} video liên tiếp bị chặn. Cập nhật phiên đăng nhập YouTube hoặc đợi một lúc, rồi bấm Tiếp tục. | Mở phiên YouTube |
| `COOKIES_EXPIRED` | Đã tạm dừng vì phiên đăng nhập YouTube hết hạn | Cần xuất lại cookies từ tài khoản phụ và cập nhật. | Mở phiên YouTube |
| `TELEGRAM_AUTH` | Đã tạm dừng vì Telegram từ chối gửi | Kiểm tra bot có là quản trị viên của kênh không, và token cùng ID kênh có đúng không. Sửa xong bấm Tiếp tục. | Tiếp tục |

### 7.5 Câu chữ cho từng mã lỗi (nguồn: `app/ui_copy.py::ERROR_COPY`)
Cột *Nên làm* hiển thị ở modal chi tiết; cột *Nút* là hành động gắn kèm (`retry`, `open_cookies`, `delete`, hoặc không có).

| `error_code` | Tiêu đề | Chuyện gì đã xảy ra | Nên làm | Nút |
|--------------|---------|---------------------|---------|-----|
| `VIDEO_UNAVAILABLE` | Video không còn xem được | Video đã bị xóa, đặt riêng tư hoặc không còn trên YouTube. | Xóa khỏi danh sách nếu không cần nữa. | delete |
| `AGE_RESTRICTED` | Video giới hạn độ tuổi | YouTube yêu cầu đăng nhập tài khoản đã xác minh tuổi mới cho tải. | Cập nhật phiên đăng nhập YouTube rồi thử lại. | open_cookies |
| `MEMBERS_ONLY` | Video dành cho thành viên kênh | Chỉ tài khoản đang là thành viên của kênh mới tải được. | Cập nhật phiên đăng nhập bằng tài khoản thành viên. | open_cookies |
| `GEO_BLOCKED` | Video bị chặn ở khu vực của máy chủ | YouTube không cho xem video này từ quốc gia đặt máy chủ. | Cần chạy hệ thống ở máy chủ thuộc khu vực khác. | |
| `LIVE_NOT_ARCHIVABLE` | Video chưa phát xong | Video đang phát trực tiếp hoặc chưa công chiếu. | Thử lại sau khi buổi phát kết thúc. | retry |
| `BOT_DETECTED` | YouTube đang yêu cầu xác minh | YouTube nghi ngờ lượt tải tự động từ máy chủ này. | Cập nhật phiên đăng nhập YouTube. Hệ thống tự thử lại sau ít phút. | open_cookies |
| `IP_BLOCKED` | YouTube tạm giới hạn tốc độ tải | Máy chủ đã gửi quá nhiều yêu cầu trong thời gian ngắn. | Đợi một lúc, hệ thống sẽ tự thử lại. Nếu lặp lại, tăng thời gian nghỉ giữa các video. | retry |
| `COOKIES_EXPIRED` | Phiên đăng nhập YouTube đã hết hạn | Cookies đã cũ nên YouTube không chấp nhận nữa. | Xuất lại cookies từ tài khoản phụ và cập nhật. | open_cookies |
| `NO_COMPATIBLE_FORMAT` | Không tìm được bản video phù hợp | Thường do công cụ tải đã cũ hoặc YouTube vừa đổi cách phát. | Cập nhật yt-dlp theo hướng dẫn vận hành rồi thử lại. | retry |
| `FILE_TOO_LARGE` | Video quá lớn để gửi lên Telegram | Dù đã hạ xuống chất lượng thấp nhất, dung lượng vẫn vượt giới hạn khoảng 1,9 GB. | Hiện chưa hỗ trợ cắt nhỏ video. | |
| `INSUFFICIENT_DISK` | Ổ cứng không đủ chỗ | Cần thêm dung lượng trống để tải video này. | Giải phóng ổ cứng rồi thử lại. | retry |
| `DOWNLOAD_FAILED` | Tải video chưa thành công | Có thể do mạng chập chờn hoặc YouTube ngắt kết nối. | Thử lại. Nếu lặp lại, xem nhật ký. | retry |
| `MERGE_FAILED` | Ghép hình và tiếng chưa thành công | Hai phần hình và tiếng đã tải nhưng chưa ghép được. | Thử lại. Nếu lặp lại, xem nhật ký. | retry |
| `PROBE_FAILED` | Không đọc được tệp video đã tải | Tệp tải về có thể bị hỏng. | Thử lại để tải lại từ đầu. | retry |
| `UPLOAD_FAILED` | Gửi lên Telegram chưa thành công | Kết nối tới Telegram bị gián đoạn hoặc Telegram từ chối tạm thời. | Thử lại. Nếu lặp lại, xem nhật ký. | retry |
| `TELEGRAM_AUTH` | Telegram không cho phép gửi | Bot chưa là quản trị viên của kênh, hoặc token hay ID kênh chưa đúng. | Kiểm tra cấu hình Telegram, rồi bấm Tiếp tục. | |
| `CANCELLED` | Đã dừng theo yêu cầu | Bạn đã dừng video này khi đang xử lý. | Bấm Thử lại nếu muốn làm tiếp. | retry |
| `UNKNOWN` | Gặp lỗi chưa rõ nguyên nhân | Hệ thống chưa nhận diện được lỗi này. | Mở nhật ký để xem chi tiết. | retry |

### 7.6 Thông báo (toast) mẫu
| Hành động | Thành công | Thất bại |
|-----------|-----------|----------|
| Thêm vào danh sách | "Đã thêm 5 video vào danh sách. 2 video đã có sẵn nên được bỏ qua." (bỏ vế sau nếu không trùng) | "Không có link YouTube hợp lệ. Kiểm tra lại các dòng đã dán." |
| Dòng không hợp lệ | "1 dòng không phải link YouTube: {dòng}." (tối đa 3 dòng, còn lại "và 4 dòng khác") | |
| Thử lại | "Đã đưa video về danh sách chờ." | "Không thể thử lại video này lúc này." |
| Thử lại tất cả | "Đã đưa 7 video lỗi về danh sách chờ." | |
| Dừng video | "Đang dừng video này." | "Video này không còn đang xử lý." |
| Xóa khỏi danh sách | "Đã xóa khỏi danh sách." | "Video đang xử lý nên chưa thể xóa. Hãy dừng video trước." |
| Tạm dừng / Tiếp tục | "Sẽ dừng sau video này." / "Đã tiếp tục." | "Ổ cứng còn quá ít, chưa thể tiếp tục." |
| Cập nhật phiên YouTube | "Đã cập nhật phiên đăng nhập YouTube." | "Tệp không phải cookies.txt hợp lệ của YouTube." |

### 7.7 Định dạng hiển thị (`Intl`, không thêm thư viện)
- Số: `Intl.NumberFormat('vi-VN')` → "1.280"; thập phân dùng dấu phẩy: "3,1 MB/s", "5,0 GB".
- Dung lượng: dưới 1 GB hiển thị MB không thập phân ("411 MB"); từ 1 GB hiển thị 1 chữ số thập phân.
- Thời lượng video: "45 phút", "1 giờ 32 phút", "2 phút 10 giây" (dưới 1 phút: "40 giây").
- ETA: "còn khoảng 1 phút 20 giây"; dưới 10 giây: "sắp xong"; không biết: bỏ dòng.
- Thời điểm: hôm nay "14:05 hôm nay", gần đây tương đối bằng `Intl.RelativeTimeFormat('vi')` ("2 giờ trước") kèm `title` là thời điểm đầy đủ `dd/MM/yyyy HH:mm` theo giờ trình duyệt; xa hơn dùng "14/03/2021". Máy chủ luôn trả UTC; chuyển ở trình duyệt qua thẻ `<time datetime="...">`.

## 8. Truy cập được (bắt buộc)
- `<html lang="vi">`; có liên kết "Bỏ qua tới nội dung" đầu trang (ẩn đến khi focus).
- Tương phản chữ ≥ 4,5:1; thành phần giao diện (viền ô nhập, tiến độ) ≥ 3:1. Không truyền đạt thông tin chỉ bằng màu (chip luôn có biểu tượng và chữ).
- Vòng focus nhìn thấy rõ: `focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand focus-visible:ring-offset-2`.
- Mục tiêu bấm ≥ 44×44px; khoảng cách giữa hai nút kề nhau ≥ 8px.
- Mọi thao tác dùng được bằng bàn phím (Tab, Enter, Space, Esc). Modal/drawer khóa tiêu điểm.
- `aria-live="polite"` cho vùng toast và dòng tiến độ (cập nhật tối đa mỗi 5 giây để trình đọc màn hình không bị ngập); `role="progressbar"` có `aria-valuemin/max/now` và `aria-label` "Tiến độ video đang xử lý".
- Phóng to 200% vẫn không cuộn ngang; ảnh bìa trang trí dùng `alt=""`.

## 9. Triển khai trong code

### 9.1 `app/ui_copy.py` (nguồn duy nhất cho mọi câu chữ)
```python
STATUS_LABEL: dict[str, str]        # 5 trạng thái job (§7.3)
WORKER_STATE_LABEL: dict[str, str]  # 5 trạng thái worker
PHASE_LABEL: dict[str, str]         # extracting|merging|probing|thumbnail|flood_wait|downloading|uploading
PAUSE_REASON_COPY: dict[str, dict]  # {title, body, action}   (§7.4)
ERROR_COPY: dict[str, dict]         # {title, what, hint, action}  (§7.5), đủ 18 mã lỗi
TOAST_COPY: dict[str, str]          # mẫu toast (§7.6) có placeholder {n}...

def error_copy(code: str | None) -> dict: ...   # mã lạ/None → UNKNOWN
def copy_bundle() -> dict: ...                  # dict JSON-serializable cho phía trình duyệt
```
`index.html` nhúng `copy_bundle()` bằng `<script type="application/json" id="ui-copy">` (qua `tojson`, không `|safe`); `app.js` đọc khối này, **không** tự gõ câu chữ lần thứ hai. Jinja filter/macros dùng chính các hàm trên.

### 9.2 Mẫu Jinja (`partials/macros.html`)
- `icon(name, cls="")`: SVG inline từ bộ §3.5.
- `status_chip(status, detail=None)`: chip theo bảng §3.1 (nền/chữ/biểu tượng), `rounded-full px-3 py-1 text-sm font-medium`.
- `btn(kind, ...)`: ba kiểu nút §5.8, đảm bảo `min-h-11`, focus ring.
Không viết lặp lớp Tailwind cho nút/chip ở nơi khác.

### 9.3 Cấu trúc template
`base.html` (head §3.2, skip link, vùng toast, vùng modal, vùng drawer), `login.html`, `index.html`, `partials/stats.html` (chip lọc + dòng tổng kết), `partials/jobs_table.html` (danh sách **hàng** §5.7, giữ tên cũ để khớp `DATABASE_AND_API.md`), `partials/job_detail.html`, `partials/macros.html`. Phần tử bắt buộc có `id`: `#stats`, `#jobs-table`, `#active-job`, `#toasts`, `#modal`, `#drawer`.

### 9.4 Kiểm thử tự động bắt buộc
- **`tests/unit/test_ui_copy.py`:** `ERROR_COPY` có đủ khóa của `ERROR_CATALOG` (18 mã); `PAUSE_REASON_COPY` đủ 5 lý do; `STATUS_LABEL` đủ 5 trạng thái; `WORKER_STATE_LABEL` đủ 5; tiêu đề ≤ 60 ký tự; không chứa `!`, "xin lỗi", "rất tiếc", "oops"; không chứa `·`, ` — `, `→`, emoji.
- **`tests/unit/test_ui_rules.py`:** quét `app/templates/**` và `app/static/app.js`, **fail** nếu gặp:
  - Lớp màu mặc định của Tailwind: regex `(bg|text|border|ring|fill|stroke|from|via|to|divide|placeholder|outline|decoration|accent)-(slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-\d{2,3}` (chỉ cho phép token ở §3.1, cùng `white`, `transparent`, `current`).
  - `bg-gradient-`, `bg-clip-text`, `text-transparent`, `backdrop-blur`, `backdrop-filter`, `shadow-xl`, `shadow-2xl`, `drop-shadow`, `rounded-3xl`, `uppercase`, `tracking-wide`, `tracking-wider`, `tracking-widest`, `font-black`, `animate-`.
  - `font-mono` ở bất kỳ tệp nào ngoài `partials/job_detail.html`.
  - Emoji hoặc ký hiệu dạng emoji (`[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]`), ký tự `→`, `·`, chuỗi ` — `.
  - `confirm(`, `alert(`, `prompt(` trong JS; `|safe` trong template.
  - Văn bản hiển thị (sau khi bỏ thẻ, `<script>`, `<style>`) chứa từ `job`, `worker`, `queue`, `enqueue`, `payload`, `pipeline`, `SSE`, `FloodWait`, `cooldown` (không phân biệt hoa thường).
  - Cỡ chữ nhỏ hơn 14px: `text-xs`, `text-[10px]`…`text-[13px]`.
- **Script tương phản** trong `tests/unit/test_ui_rules.py`: tính tỉ lệ tương phản cho các cặp ở §3.1 bằng công thức WCAG, assert ≥ 4,5 (chữ) và ≥ 3 (`edge`, phần đầy tiến độ so với nền track).

### 9.5 Tự rà soát trước khi báo xong (Agent làm đủ hai lượt)
**Lượt 1, kế hoạch:** viết (trong phản hồi, ≤ 15 dòng) bảng token màu/chữ/bố cục đang dùng, đối chiếu với §2.1 và §2.2; nếu một lựa chọn trông như mặc định bạn sẽ dùng cho *bất kỳ* dashboard nào, sửa và ghi lý do vào `docs/DECISIONS.md`.
**Lượt 2, kiểm tra thành phẩm:** nếu có công cụ chụp màn hình/trình duyệt, chụp ở **1280px và 390px**, kiểm: (a) nhìn lướt 3 giây có trả lời được ba câu hỏi ở §1 không; (b) chỉ có một điểm nhấn; (c) không cuộn ngang; (d) không còn chữ nhỏ hơn 14px; (e) mọi chip có biểu tượng + chữ. Nếu không chụp được, nêu rõ trong báo cáo là *chưa kiểm tra bằng mắt* và dựa vào hai file test ở §9.4.

## 10. Checklist Definition of Done cho UI
- [ ] Màu chỉ dùng token §3.1; `test_ui_rules` và `test_ui_copy` xanh.
- [ ] Phông Be Vietnam Pro hiển thị đúng dấu tiếng Việt; không chữ nào dưới 14px.
- [ ] Chỉ **một** nút `brand` đặc mỗi màn hình; chỉ **một** điểm nhấn (thẻ "Đang xử lý").
- [ ] Không bảng nhiều cột: danh sách là các hàng 4 thông tin; mã video và mã lỗi thô chỉ nằm trong "Thông tin kỹ thuật".
- [ ] Không emoji, không gradient, không kính mờ, không bóng ở thẻ thường, không animation ngoài §3.6.
- [ ] Mọi mã lỗi (18), lý do tạm dừng (5), trạng thái job (5), trạng thái worker (5) có câu chữ tiếng Việt thân thiện; lỗi luôn nói "nên làm gì".
- [ ] Xóa khỏi danh sách luôn nói rõ **không** xóa video trên Telegram.
- [ ] Dùng được hoàn toàn bằng bàn phím; modal khóa tiêu điểm; `aria-live` cho toast và tiến độ.
- [ ] Xem tốt ở 390px và 1280px, không cuộn ngang, ảnh bìa hỏng có dự phòng.
- [ ] Mọi số/ngày giờ theo `vi-VN`, giờ hiển thị theo trình duyệt.
