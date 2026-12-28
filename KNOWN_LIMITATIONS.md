# Giới hạn v0.2

- Các ngôn ngữ và runner có mức kiểm chứng khác nhau. Máy chạy cần đúng toolchain, dependency và cấu hình.
- Z3 làm việc trên tập con Python đã mô hình hóa. PROVEN_ALL_X giới hạn theo tiền điều kiện, miền và thuộc tính trong evidence. Async, float và binding động ngoài mô hình phải được xem theo trạng thái riêng.
- Audit hook và trust gate không phải OS security sandbox. Chỉ cấp quyền cho source mà người vận hành tin cậy. Dùng môi trường cô lập phù hợp khi cần đánh giá workload chưa tin cậy.
- hard_memory_limit=false. Peak RSS là phép lấy mẫu, phụ thuộc workload, có thể bỏ lỡ đỉnh ngắn và cộng trùng trang dùng chung.
- ACCEPTED với AI-generated test xác nhận kết quả chạy đề xuất. Oracle nghiệp vụ cần kiểm chứng độc lập, functional_evidence=false.
- Fuzz là nghĩa vụ tùy chọn theo gate hiện tại. Gate PASS có thể đi cùng fuzz chưa hoàn thành hoặc không có target.
- Hủy ở Jaika có thể dừng chờ phản hồi AI, chưa bảo đảm request phía provider đã dừng.
- Môi trường đã nghiệm thu là Windows x64 và môi trường build Python 3.13.14 đã pin. Kết quả không mở rộng sang runtime hoặc nền tảng chưa thử.
