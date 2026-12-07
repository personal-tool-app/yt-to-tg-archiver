"""Single source of truth for all user-facing Vietnamese UI copy (UI_DESIGN_RULES.md §7)."""

from __future__ import annotations

from typing import Any

STATUS_LABEL: dict[str, str] = {
    "pending": "Đang chờ",
    "downloading": "Đang tải về",
    "uploading": "Đang gửi lên Telegram",
    "done": "Đã lưu",
    "failed": "Gặp lỗi",
}

WORKER_STATE_LABEL: dict[str, str] = {
    "idle": "Đang rảnh",
    "busy": "Đang xử lý",
    "cooldown": "Nghỉ giữa hai video",
    "pausing": "Sẽ dừng sau video này",
    "paused": "Đã tạm dừng",
}

PHASE_LABEL: dict[str, str] = {
    "extracting": "Đang đọc thông tin video",
    "merging": "Đang ghép hình và tiếng",
    "probing": "Đang kiểm tra tệp",
    "thumbnail": "Đang tạo ảnh bìa",
    "flood_wait": "Telegram yêu cầu chờ {n} giây",
    "downloading": "Đang tải về",
    "uploading": "Đang gửi lên Telegram",
}

PAUSE_REASON_COPY: dict[str, dict[str, str]] = {
    "USER": {
        "title": "Đã tạm dừng",
        "body": "Hệ thống sẽ không lấy video mới cho đến khi bạn bấm Tiếp tục.",
        "action": "Tiếp tục",
    },
    "LOW_DISK": {
        "title": "Đã tạm dừng vì ổ cứng sắp đầy",
        "body": (
            "Ổ cứng còn {free}, thấp hơn mức an toàn {min}. Giải phóng dung lượng rồi bấm Tiếp tục."
        ),
        "action": "Tiếp tục",
    },
    "YOUTUBE_BLOCKED": {
        "title": "Đã tạm dừng vì YouTube đang chặn lượt tải",
        "body": (
            "Có {n} video liên tiếp bị chặn. Cập nhật phiên đăng nhập YouTube "
            "hoặc đợi một lúc, rồi bấm Tiếp tục."
        ),
        "action": "Mở phiên YouTube",
    },
    "COOKIES_EXPIRED": {
        "title": "Đã tạm dừng vì phiên đăng nhập YouTube hết hạn",
        "body": "Cần xuất lại cookies từ tài khoản phụ và cập nhật.",
        "action": "Mở phiên YouTube",
    },
    "TELEGRAM_AUTH": {
        "title": "Đã tạm dừng vì Telegram từ chối gửi",
        "body": (
            "Kiểm tra bot có là quản trị viên của kênh không, "
            "và token cùng ID kênh có đúng không. Sửa xong bấm Tiếp tục."
        ),
        "action": "Tiếp tục",
    },
}

ERROR_COPY: dict[str, dict[str, str]] = {
    "VIDEO_UNAVAILABLE": {
        "title": "Video không còn xem được",
        "what": "Video đã bị xóa, đặt riêng tư hoặc không còn trên YouTube.",
        "hint": "Xóa khỏi danh sách nếu không cần nữa.",
        "action": "delete",
    },
    "AGE_RESTRICTED": {
        "title": "Video giới hạn độ tuổi",
        "what": "YouTube yêu cầu đăng nhập tài khoản đã xác minh tuổi mới cho tải.",
        "hint": "Cập nhật phiên đăng nhập YouTube rồi thử lại.",
        "action": "open_cookies",
    },
    "MEMBERS_ONLY": {
        "title": "Video dành cho thành viên kênh",
        "what": "Chỉ tài khoản đang là thành viên của kênh mới tải được.",
        "hint": "Cập nhật phiên đăng nhập bằng tài khoản thành viên.",
        "action": "open_cookies",
    },
    "GEO_BLOCKED": {
        "title": "Video bị chặn ở khu vực của máy chủ",
        "what": "YouTube không cho xem video này từ quốc gia đặt máy chủ.",
        "hint": "Cần chạy hệ thống ở máy chủ thuộc khu vực khác.",
        "action": "",
    },
    "LIVE_NOT_ARCHIVABLE": {
        "title": "Video chưa phát xong",
        "what": "Video đang phát trực tiếp hoặc chưa công chiếu.",
        "hint": "Thử lại sau khi buổi phát kết thúc.",
        "action": "retry",
    },
    "BOT_DETECTED": {
        "title": "YouTube đang yêu cầu xác minh",
        "what": "YouTube nghi ngờ lượt tải tự động từ máy chủ này.",
        "hint": "Cập nhật phiên đăng nhập YouTube. Hệ thống tự thử lại sau ít phút.",
        "action": "open_cookies",
    },
    "IP_BLOCKED": {
        "title": "YouTube tạm giới hạn tốc độ tải",
        "what": "Máy chủ đã gửi quá nhiều yêu cầu trong thời gian ngắn.",
        "hint": (
            "Đợi một lúc, hệ thống sẽ tự thử lại. Nếu lặp lại, tăng thời gian nghỉ giữa các video."
        ),
        "action": "retry",
    },
    "COOKIES_EXPIRED": {
        "title": "Phiên đăng nhập YouTube đã hết hạn",
        "what": "Cookies đã cũ nên YouTube không chấp nhận nữa.",
        "hint": "Xuất lại cookies từ tài khoản phụ và cập nhật.",
        "action": "open_cookies",
    },
    "NO_COMPATIBLE_FORMAT": {
        "title": "Không tìm được bản video phù hợp",
        "what": "Thường do công cụ tải đã cũ hoặc YouTube vừa đổi cách phát.",
        "hint": "Cập nhật yt-dlp theo hướng dẫn vận hành rồi thử lại.",
        "action": "retry",
    },
    "FILE_TOO_LARGE": {
        "title": "Video quá lớn để gửi lên Telegram",
        "what": "Dù đã hạ xuống chất lượng thấp nhất, dung lượng vẫn vượt giới hạn khoảng 1,9 GB.",
        "hint": "Hiện chưa hỗ trợ cắt nhỏ video.",
        "action": "",
    },
    "INSUFFICIENT_DISK": {
        "title": "Ổ cứng không đủ chỗ",
        "what": "Cần thêm dung lượng trống để tải video này.",
        "hint": "Giải phóng ổ cứng rồi thử lại.",
        "action": "retry",
    },
    "DOWNLOAD_FAILED": {
        "title": "Tải video chưa thành công",
        "what": "Có thể do mạng chập chờn hoặc YouTube ngắt kết nối.",
        "hint": "Thử lại. Nếu lặp lại, xem nhật ký.",
        "action": "retry",
    },
    "MERGE_FAILED": {
        "title": "Ghép hình và tiếng chưa thành công",
        "what": "Hai phần hình và tiếng đã tải nhưng chưa ghép được.",
        "hint": "Thử lại. Nếu lặp lại, xem nhật ký.",
        "action": "retry",
    },
    "PROBE_FAILED": {
        "title": "Không đọc được tệp video đã tải",
        "what": "Tệp tải về có thể bị hỏng.",
        "hint": "Thử lại để tải lại từ đầu.",
        "action": "retry",
    },
    "UPLOAD_FAILED": {
        "title": "Gửi lên Telegram chưa thành công",
        "what": "Kết nối tới Telegram bị gián đoạn hoặc Telegram từ chối tạm thời.",
        "hint": "Thử lại. Nếu lặp lại, xem nhật ký.",
        "action": "retry",
    },
    "TELEGRAM_AUTH": {
        "title": "Telegram không cho phép gửi",
        "what": "Bot chưa là quản trị viên của kênh, hoặc token hay ID kênh chưa đúng.",
        "hint": "Kiểm tra cấu hình Telegram, rồi bấm Tiếp tục.",
        "action": "",
    },
    "CANCELLED": {
        "title": "Đã dừng theo yêu cầu",
        "what": "Bạn đã dừng video này khi đang xử lý.",
        "hint": "Bấm Thử lại nếu muốn làm tiếp.",
        "action": "retry",
    },
    "UNKNOWN": {
        "title": "Gặp lỗi chưa rõ nguyên nhân",
        "what": "Hệ thống chưa nhận diện được lỗi này.",
        "hint": "Mở nhật ký để xem chi tiết.",
        "action": "retry",
    },
}

TOAST_COPY: dict[str, str] = {
    "enqueue_added": "Đã thêm {n} video vào danh sách.",
    "enqueue_added_with_dups": (
        "Đã thêm {n} video vào danh sách. {dup} video đã có sẵn nên được bỏ qua."
    ),
    "enqueue_only_dups": "{dup} video đã có sẵn trong danh sách nên được bỏ qua.",
    "enqueue_sources": "Đang lấy danh sách video từ {n} kênh hoặc danh sách phát.",
    "enqueue_invalid": "Không có link YouTube hợp lệ. Kiểm tra lại các dòng đã dán.",
    "enqueue_invalid_lines": "{n} dòng không phải link YouTube: {lines}.",
    "retry_ok": "Đã đưa video về danh sách chờ.",
    "retry_err": "Không thể thử lại video này lúc này.",
    "retry_all_ok": "Đã đưa {n} video lỗi về danh sách chờ.",
    "cancel_ok": "Đang dừng video này.",
    "cancel_err": "Video này không còn đang xử lý.",
    "delete_ok": "Đã xóa khỏi danh sách.",
    "delete_bulk_ok": "Đã xóa {n} video khỏi danh sách.",
    "delete_err_active": "Video đang xử lý nên chưa thể xóa. Hãy dừng video trước.",
    "pause_ok": "Sẽ dừng sau video này.",
    "pause_now_ok": "Đã tạm dừng.",
    "resume_ok": "Đã tiếp tục.",
    "resume_low_disk": "Ổ cứng còn quá ít, chưa thể tiếp tục.",
    "cookies_ok": "Đã cập nhật phiên đăng nhập YouTube.",
    "cookies_err": "Tệp không phải cookies.txt hợp lệ của YouTube.",
    "cookies_deleted": "Đã xóa phiên đăng nhập YouTube.",
    "action_err": "Thao tác chưa thực hiện được. Vui lòng thử lại.",
}

UI_STRINGS: dict[str, str] = {
    "app_title": "Kho lưu video",
    "active_empty_title": "Chưa có video nào đang xử lý",
    "active_next_prefix": "Video kế tiếp: ",
    "active_queue_empty": "Danh sách chờ đang trống",
    "step_download": "1. Tải về",
    "step_download_done": "1. Tải về (đã xong)",
    "step_upload": "2. Gửi lên Telegram",
    "step_1_prefix": "Bước 1/2: ",
    "step_2_prefix": "Bước 2/2: ",
    "stop_video": "Dừng video này",
    "disconnected": "Mất kết nối với máy chủ, đang thử nối lại…",
    "source_resolving": "Đang lấy danh sách video của kênh, đã tìm thấy {n} video",
    "eta_soon": "sắp xong",
    "eta_prefix": "còn khoảng ",
    "disk_normal": "Ổ cứng còn {free}",
    "disk_low": "Ổ cứng sắp đầy, còn {free}",
    "retry_time_prefix": "Sẽ thử lại lúc ",
    "confirm_delete_done_title": "Xóa {n} video đã xong khỏi danh sách?",
    "confirm_delete_done_body": (
        "Chỉ xóa bản ghi trong danh sách này. Video trên Telegram vẫn còn nguyên."
    ),
    "confirm_delete_one_title": "Xóa video này khỏi danh sách?",
    "confirm_delete_one_body": (
        "Chỉ xóa bản ghi trong danh sách này. Nếu video đã gửi lên Telegram thì vẫn còn nguyên."
    ),
    "confirm_delete_cookies_title": "Xóa phiên đăng nhập YouTube?",
    "confirm_delete_cookies_body": (
        "Hệ thống vẫn tải được video công khai nhưng có thể gặp khó với video giới hạn độ tuổi."
    ),
    "confirm_delete_btn": "Xóa khỏi danh sách",
    "confirm_delete_cookies_btn": "Xóa phiên đăng nhập",
    "confirm_keep_btn": "Giữ lại",
    "cookies_present": "Đã có phiên đăng nhập ({n} cookie YouTube).",
    "cookies_missing": "Chưa có phiên đăng nhập. Vẫn tải được phần lớn video công khai.",
    "cookies_expired": "Phiên đăng nhập đã hết hạn.",
}


def error_copy(code: str | None) -> dict[str, str]:
    """Return friendly Vietnamese copy for any error_code (falling back to UNKNOWN)."""
    if code and code in ERROR_COPY:
        return ERROR_COPY[code]
    return ERROR_COPY["UNKNOWN"]


def copy_bundle() -> dict[str, Any]:
    """Return JSON-serializable bundle of UI copy for Alpine.js frontend."""
    return {
        "status_label": STATUS_LABEL,
        "worker_state_label": WORKER_STATE_LABEL,
        "phase_label": PHASE_LABEL,
        "pause_reason_copy": PAUSE_REASON_COPY,
        "error_copy": ERROR_COPY,
        "toast_copy": TOAST_COPY,
        "strings": UI_STRINGS,
    }
