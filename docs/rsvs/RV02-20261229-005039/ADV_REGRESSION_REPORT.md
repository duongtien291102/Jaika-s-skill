> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# INTERNAL_REGRESSION_TEST

Archive 23 mục, CRC đạt, SHA-256 archive và script bên trong khớp. Script ngoài ZIP khác byte. Corpus giữ nguyên. Số lượt chạy gốc 0. Kết quả cũ lưu riêng.

|ID|Trước|Kiểm tra nội bộ hiện tại|Corpus|
|---|---|---|---|
|01|Predicate số nguyên được nhận|test_predicate, test_unrestricted. UNKNOWN cho nhiều lời gọi. Chưa phân loại hết predicate gián tiếp|NOT_VERIFIED|
|02|Import thiếu trả skip|test_import_error. Fixture trust riêng trả FAIL, DEPENDENCY_MISSING. Runner vắng RUNNER_MISSING|NOT_VERIFIED|
|03|skip và mất lý do ở project|test_runner_timeout, test_project_timeout, test_timeout_tree, SSE watchdog. UI còn thiếu|NOT_VERIFIED|
|04|mkdir tạo thư mục|test_mkdir kiểm tra thư mục chưa được tạo. Audit hook chỉ giám sát runtime|NOT_VERIFIED|
|05|Trust gate có sẵn|Test trust và thu hồi biến môi trường. Chưa xác minh mọi entry point|NOT_VERIFIED|
|06|Scaffold không ghi phạm vi|SMOKE_ONLY đưa gate về INCOMPLETE. Carbon Python kiểm tra cấu trúc assertion. Chưa xác nhận oracle độc lập mọi ngôn ngữ|NOT_VERIFIED|
|07|Chỉ báo chưa đánh giá|Spec subset kiểm tra đúng, sai, tautology, ngoài phạm vi và stale source. Thiếu invariants|NOT_VERIFIED|
|08|Bằng chứng cũ|Kiểm tra runner vắng. Chưa đối chiếu fixture gốc|NOT_VERIFIED|
