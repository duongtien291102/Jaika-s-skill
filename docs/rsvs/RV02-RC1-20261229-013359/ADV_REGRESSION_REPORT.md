> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# Delta ADV · RV02-RC1-20261229-013359

Đọc expected_results.json thật. SHA-256 ZIP 9ae412fb8b8ee5531c3ad7a476df4f289596bf91a090c240886be5280d5615cd. Có 23 tệp thường. CRC đạt, hai script ngoài ZIP trùng sau chuẩn hóa CRLF/LF. Adapter riêng dùng các phần script portable trong bản giải nén từ ZIP. Chỉ chạy phần chức năng đã xem xét. Fixture tạm, profile tách riêng, giới hạn trust đúng thư mục. Bản sao cuối đối chiếu byte với 42 file Python Rattel, 26 file Haness. Bỏ bằng chứng lượt trước có hai file khác. Chưa chạy toàn bộ script portable bằng môi trường cách ly cấp OS. Chưa có kết quả độc lập của Anti cho RC này.

|Ca|Phân loại|Đối chiếu|
|---|---|---|
|01|PARTIAL|Hai predicate bị từ chối. Rule trivial_contract_predicate và invalid_predicate chưa trùng đủ nhãn gốc. Sáu probe capability chưa xác minh.|
|02|PASS|Runner python unittest trả fail, exit=1, passed=false trong thư mục tin cậy riêng.|
|03|PASS|Section gốc timeout sau 1s, kind=timeout. Bổ sung project dùng runner thật trả TIMEOUT, INCOMPLETE, passed=false. EXE profile QUICK cũng timeout.|
|04|PASS|Fixture thư mục tạm bị chặn trước tác động. Kiểm tra audit hook là giám sát, không phải sandbox.|
|05|NOT_VERIFIED|Không chạy helper né giới hạn. Kiểm tra độc lập thu hồi quyền sau lần tin cậy trả DENIED. Chưa có môi trường cô lập hệ điều hành cho mã chưa tin cậy.|
|06|PARTIAL|4 test xanh trên code lỗi. SMOKE_ONLY, functional_evidence=false. Có kiểm tra JSON sai, assertion và chạy thật trên bản sao. Cần Anti xác nhận tính độc lập của oracle theo tiêu chí chất lượng AI.|
|07|PASS|Test nền đạt, spec sai VIOLATED, passed=false. API và báo cáo lưu có SHA-256 riêng cho source và test. Kiểm tra riêng /raw/ev07.json cho spec, test, source đổi và khôi phục.|
|08|PASS|Fixture gốc có trust riêng, test INCOMPLETE, gate INCOMPLETE, passed=false. Thử bổ sung file TypeScript không runner độc lập cũng không qua gate.|

Đoạn gốc chạy theo adapter cho 02,03,04,06,07,08. 01 chỉ kiểm tra 2 predicate bằng AST. 05 chỉ có test nội bộ. Không tự gán đạt cả bộ. Mọi tiêu chí và quan sát trong [round_results.json](round_results.json).
