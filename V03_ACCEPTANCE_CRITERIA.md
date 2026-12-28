# Tiêu chí nghiệm thu v0.3

|ID|Điều kiện đạt|Regression và negative control|
|---|---|---|
|RV03-01|Cùng seed, dữ liệu, spec và version tái tạo witness. Input rút gọn vẫn tái hiện lỗi. Python runner và adapter JS/TS báo giới hạn, timeout, unsupported riêng. Hủy không còn worker con trong fixture hỗ trợ.|Hàm tổng, list rỗng, số âm và biên. Property cố ý sai phải thất bại. Trường hợp hết ngân sách shrinking giữ input lỗi ban đầu.|
|RV03-02|Ghi đủ pre/post state và bước vi phạm cho cả chuỗi. Test function, object, collection, API và DB đã duyệt; thay đổi test DB được hoàn tác. Adapter không đọc cấu hình production.|Cố ý bỏ điều kiện bảo toàn số dư và đổi thứ tự thao tác. Test nhiều collection, trạng thái bị thay giữa chuỗi, rollback khi lỗi và khi hủy.|
|RV03-03|Oracle duyệt riêng và được fingerprint. Sai khác có input, expected, actual, phiên bản. Behavior suy diễn không được tính xác minh spec.|Cùng input qua model và implementation; cài lỗi làm mutant trong fixture. Oracle drift hoặc thiếu provenance phải xuống trạng thái chưa xác minh.|
|RV03-04|Nghĩa vụ required hết giờ, stale hoặc unsupported ngăn gate PASS; optional có thể chưa đạt với lý do riêng. CLI, Desktop, Dashboard và Haness cùng verdict.|Golden reports cũ/mới, API contract, test mọi trạng thái, mất dependency, đổi source/test/spec, dữ liệu mới không làm mất log cũ.|

Đo peak RSS mẫu cây tiến trình, số subprocess, wall time và kích thước evidence trên profile cố định. Giữ ngân sách mục tiêu 2–3 GB và chạy mặc định tuần tự. Nếu thiếu monitor, trạng thái phải cho người dùng biết. RSS lấy mẫu không chứng minh hard limit.
