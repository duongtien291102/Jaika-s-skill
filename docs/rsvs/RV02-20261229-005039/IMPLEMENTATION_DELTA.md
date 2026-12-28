> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# Delta

- F-NEW-02. Trước sửa PROVEN_ALL_X khi abs bị shadow. smt_prover.py thu thập binding AST bảo thủ gồm async, alias, delete, pattern, tham số và wildcard. test_bindings đối chiếu coroutine thật và UNSUPPORTED. Có thể từ chối cả binding ở scope khác. Chưa mô hình hóa globals động.
- F-NEW-01. Trước sửa tuple bỏ qua adequacy. Sau sửa cấp biến độc lập đệ quy theo thành phần. test_output kiểm tra scalar, tuple, tautology và hợp đồng hữu ích. Chỉ chứng minh công thức trong mô hình.
- F-NEW-03. Trước thiếu psutil trả unavailable. governor.py trả RESOURCE_MONITOR_UNAVAILABLE, hard_memory_limit=false. test_monitor mô phỏng thiếu dependency. desktop/build.ps1 thu thập psutil và đọc RSS khi build.
- RV-01/02/03/04 có test vi phân, witness, scope và adequacy. Chưa xác minh mọi witness. RV-05 có thời gian, RSS lấy mẫu và test cleanup thật. RV-06 có fingerprint và stale source. RV-15 chặn gate khi còn test sinh chờ review hoặc spec chưa đánh giá. Spec chỉ hỗ trợ hàm int đơn giản, một return, toán tử giới hạn và target duy nhất. DOMAIN_CHECKED mô tả miền của hậu điều kiện.
- Vòng đầu có 2 lỗi Rattel do fixture bị scanner quét và 1 lỗi Haness do parser bỏ glob Jest. Đã sửa cách đặt fixture và xử lý chuỗi có dấu nháy. 10 test mục tiêu đạt trước vòng tổng cuối.
