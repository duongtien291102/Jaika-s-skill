> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# Rattel v0.2 · RV02-20261229-005039 · Chờ kiểm toán độc lập

Chưa nghiệm thu P0. 0/8 ADV gốc đã chạy. Kết quả nội bộ Windows:

|Suite|Đạt|Thời gian tiến trình|Peak RSS lấy mẫu cây tiến trình|
|---|---:|---:|---:|
|haness_be|57/57|9.061 s|85.94 MiB|
|rattel_be|123/123|19.849 s|197.66 MiB|

Hai suite chạy tuần tự, lấy mẫu khoảng 50 ms. RSS có thể tính trùng trang dùng chung và bỏ lỡ đỉnh ngắn. Chưa xác minh ngân sách cứng 2–3 GB, RAM từng engine hoặc tải thực tế lớn.

Source SHA-256 a2c36ad657d70f54575a57627b2dbac2ac18dce4e43b8f970d18cd52a2dfb888. Test JSON SHA-256 8db40642702920bf63f5bcf494c44f69dffd1679fb3c7d6ce3a0765eb5b82451. Phạm vi gồm file tracked 7 repo và tệp chọn lọc Desktop/tools/examples/skills. SHA-256 trên JSON map đường dẫn tương đối sang SHA-256 nội dung, khóa sắp xếp, separators dấu phẩy và hai chấm. Fingerprint trước tính trên HEAD, khác phương pháp.

[Delta](IMPLEMENTATION_DELTA.md) · [ADV](ADV_REGRESSION_REPORT.md) · [Windows](WINDOWS_VERIFICATION_REPORT.md) · [Git](GIT_SYNC_REPORT.md) · [Manifest](SNAPSHOT_MANIFEST.json) · [Log](round_results.json)

Điều kiện còn mở gồm kiểm toán độc lập, fixture gốc, giao diện end-to-end, oracle của test sinh, Python 3.14 và ngân sách theo engine. Chưa phát hành.
