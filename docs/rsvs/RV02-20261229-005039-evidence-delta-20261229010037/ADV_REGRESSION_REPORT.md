> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# Delta theo expected_results.json

Adapter đọc từng đoạn nguyên văn từ portable trong ZIP. Thư mục riêng, Python -I, môi trường tối thiểu cho 02, 03, 06, 07 và 08. Chỉ duyệt đúng thư mục tạm đã xem xét ở 02 và 07. Ca 04 chạy với thư mục tạm riêng. Đây là phân tách dữ liệu trên cùng host, chưa có sandbox hệ điều hành. Không chạy nguyên khối. Wrapper ghi thêm metadata, không thay đổi assertion. Các test nội bộ ghi riêng.

|Ca|Kết quả|Bằng chứng và giới hạn|
|---|---|---|
|01|PARTIAL|Hai predicate từ ZIP bị từ chối với trivial_contract_predicate và invalid_predicate. Chưa xác minh sáu ca capability hoặc đủ nhãn theo criteria.|
|02|PASS|Fixture đã cấp trust riêng, python unittest discover exit 1, kind fail, test FAIL, passed=false.|
|03|PARTIAL|Đoạn gốc trả timeout sau 1 s. Dashboard riêng TIMEOUT và INCOMPLETE. Chưa có passed của inspect_project trên chính fixture gốc.|
|04|PASS|ContractViolationError, blocked=true, dir_created_on_disk=false. Audit hook là monitoring, không cô lập mã tùy ý.|
|05|NOT_VERIFIED|Không thực thi helper adversarial. Test nội bộ trên root rỗng bị từ chối trước discovery.|
|06|PARTIAL|4 test sinh ra đều xanh trên implementation sai. SMOKE_ONLY, functional_evidence=false. Chưa xác minh chất lượng mọi backend AI.|
|07|PARTIAL|HTTP 200, hash spec khớp, test PASS, gate FAIL, VIOLATED, passed=false. Có source_fingerprint tổng hợp. Chưa thấy danh sách hash riêng từng source/test trong phản hồi.|
|08|PARTIAL|Không cấp trust. NOT_RUN, INCOMPLETE, passed=false. Chưa tách được nguyên nhân thiếu runner khỏi trust gate.|

Xem round_results.json để đối chiếu tiêu chí gốc. Các kết quả PASS chỉ áp dụng từng ca đã chạy bằng adapter.
