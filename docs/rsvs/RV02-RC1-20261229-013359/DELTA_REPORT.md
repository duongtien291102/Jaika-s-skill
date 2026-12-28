> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# Thay đổi so với RV02

- UI-01. Desktop truyền quality_gate vào hàm định dạng command. Nay dùng test_status cho test, phân loại SMT, hợp đồng, Fuzz và PBT riêng; trạng thái cổng quyết định màu tổng. AST_ONLY chỉ cho biết mức phân tích. Dữ liệu cũ thiếu trường giữ nhãn chưa rõ.
- AI-01. Worker tham chiếu hàm project_copy có trong project_workflow nhưng không import. Đã nối lại provider, copy, suite và hủy. AI chỉ cung cấp danh sách dữ liệu cho hàm Python công khai tìm được. Bộ dựng cục bộ tạo testcase từ giá trị vô hướng. Không thực thi chuỗi Python do provider trả về. Cấu hình không hỗ trợ bị bỏ qua. Provider timeout, lỗi hoặc hủy và JSON sai được kiểm tra. Không biến provider thành oracle nghiệp vụ. Chỉ dùng repo đã được duyệt. Trust của bản sao có vòng đời context, không lưu quyền toàn cục.
- UI-02. Dùng metadata của từng hàm, bổ sung vào detail và render HTML đã escape. Chỉ in trường có dữ liệu. PROVEN_ALL_X giới hạn theo miền đầu vào, tiền điều kiện và postcondition được dịch.
- EV-01. ADV07 cũ chỉ kiểm tra tên key và fingerprint tổng hợp. API và báo cáo đầy đủ nay có evidence.file_sha256, spec_sha256 và spec_hash. History list chỉ có fingerprint, spec, trạng thái freshness, ID và trạng thái engine. Lịch sử nhiều dự án tốn chi phí hash lại. Không dùng kết quả cũ để thay kết quả hiện tại.
- F-NEW-04. Trước sửa, thay đổi binding builtins tại module vẫn cho PROVEN_ALL_X. RC từ chối module có side effects chưa mô hình, declaration không hỗ trợ, decorator chồng, nested và shadow. Test module động trả UNSUPPORTED. Kiểm tra tĩnh có thể loại nhầm module lành. Phạm vi phân tích không bao gồm biến đổi động tùy ý hoặc tác động sau import.
- ENV-01. Venv riêng Python 3.13. Lock, kiểm tra pip check, Z3, Hypothesis, psutil, Qt Essentials và PyInstaller. CLI/backend dùng Python của venv. Desktop dùng bản freeze cùng bộ dependency. Build từ khóa version, không đụng Python hệ thống. Chưa xác nhận Python 3.14.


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
