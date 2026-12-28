# Risk register v0.3

|Rủi ro|Tác động và tín hiệu|Biện pháp / cách thu hẹp|
|---|---|---|
|Gate sai hoặc obligations bỏ sót|False verified, khác verdict giữa consumer|Một schema + adapter v0.2; negative control; ưu tiên Alpha 1 trước mở engine.|
|Oracle sao chép logic thật|Mutant sống nhưng kết quả xanh|Rule do domain owner duyệt, khác implementation. Gắn inferred với advisory.|
|Độ phức tạp state, replay|Trace hoặc race không thể tái hiện|Seed + event trace và driver xác định; thu hẹp state, 2–4 worker.|
|I/O đến project thật|Lỗi ảnh hưởng dữ liệu người dùng|Chỉ fixture sinh, SQLite tạm, loopback và target allowlist. Thiếu trust/isolation từ chối.|
|RSS và startup nặng|Trượt 2–3 GiB|Lazy init, tuần tự, quota, sample cold/warm; bỏ JS PBT/DB ngoài SQLite trước khi tăng default.|
|Hard limit trên Windows khác monitoring|Kết luận vượt bằng chứng|Giữ false cho tới khi kiểm thử alloc, process-tree và cleanup thành công.|
|Mutation/performance nhiễu|Overhead lớn, false positive khi đo|Chọn operator nhỏ, loại equivalent đã duyệt, trung vị và p95, mỗi host có baseline riêng.|
|Schema drift và dữ liệu log nhạy cảm|Stale hoặc lộ state|Fingerprint theo rule/spec/adapter; redact; không lưu state thô mặc định; quota và kiểm tra renderer.|
|Merge phạm vi làm phình lịch|Mốc tích hợp chậm|Mỗi giai đoạn có exit gate, chọn đúng pilot; defer multi-stack và không chạy mọi microservice.|

Release review quyết định tính năng có điều kiện sau benchmark; rủi ro còn mở phải thể hiện trong capability matrix.
