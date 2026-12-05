# DECISIONS — Nhật ký quyết định thiết kế

| ID | Bước | Quyết định | Lý do |
|----|------|-----------|-------|
| `D-001` | P2.8 | Dùng `WeakKeyDictionary[Connection, asyncio.Lock]` + `ContextVar` trong `app/db.py::transaction()` | Hai coroutine cùng chia sẻ 1 `aiosqlite.Connection` sẽ lỗi `cannot start a transaction within a transaction` nếu gọi `BEGIN IMMEDIATE` đồng thời; lock theo connection giữ tính tuần tự và hỗ trợ gọi lồng nhau trong cùng task. |
