# DECISIONS — Nhật ký quyết định thiết kế

| ID | Bước | Quyết định | Lý do |
|----|------|-----------|-------|
| `D-001` | P2.8 | Dùng `WeakKeyDictionary[Connection, asyncio.Lock]` + `ContextVar` trong `app/db.py::transaction()` | Hai coroutine cùng chia sẻ 1 `aiosqlite.Connection` sẽ lỗi `cannot start a transaction within a transaction` nếu gọi `BEGIN IMMEDIATE` đồng thời; lock theo connection giữ tính tuần tự và hỗ trợ gọi lồng nhau trong cùng task. |
| `D-002` | P5.1 | Lượt 1 UI: dùng nguyên bộ token `UI_DESIGN_RULES.md` §3 (`#F4F7F6`, `#13766F`, `Be Vietnam Pro`, bán kính phân vai, 1 điểm nhấn `#active-job`, hàng 4 thông tin thay bảng 6 cột, câu chữ từ `app/ui_copy.py`) | Tránh giao diện mặc định kiểu AI/công nghiệp; bảo đảm tương phản WCAG ≥ 4,5:1, không emoji/gradient/kính mờ/chữ < 14px. |
