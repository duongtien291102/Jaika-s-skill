# Rattel v0.2.0

**APPROVED_WITH_LIMITATIONS** theo Final Independent Release Audit của Antigravity trên `RV02-RC1-20261229-013359`.

Gói Windows x64 tái sử dụng nguyên bản được nghiệm thu. Giải nén cả thư mục Jaika, giữ `_internal` cạnh EXE rồi mở `Jaika.exe`. SHA-256 gói là `c6ca22fc71cd3b4a6aa56ee34329d28ef73e9a745fe0d58e46160e1b70a6bae1`.

- Regression 185/185. Kiểm toán độc lập 7/7 ca SMT dynamic mutation. ADV-05 và ADV-06 được chấp nhận theo biện pháp giảm thiểu có phạm vi, ghi trong báo cáo.
- Desktop và Dashboard phân biệt kết quả từng engine với gate. Có log, lịch sử, phản ví dụ và kiểm tra bằng chứng đã cũ.
- Dùng trust gate cho mã được phép chạy. Audit hook và trust gate không cô lập ở cấp OS. RAM tính theo RSS lấy mẫu, `hard_memory_limit=false`.
- `PROVEN_ALL_X` chỉ áp dụng thuộc tính và miền trong mô hình Python được dịch. Fuzz là tùy chọn. Test AI chấp nhận vẫn cần review oracle nghiệp vụ. Hủy chờ AI không bảo đảm provider đã dừng.

Xem [manifest](https://github.com/duongtien291102/Jaika-s-skill/blob/rattel-v0.2.0/RELEASE_MANIFEST_V0.2.json), [hướng dẫn](https://github.com/duongtien291102/Jaika-s-skill/blob/rattel-v0.2.0/USER_GUIDE.md) và [giới hạn](https://github.com/duongtien291102/Jaika-s-skill/blob/rattel-v0.2.0/KNOWN_LIMITATIONS.md).
