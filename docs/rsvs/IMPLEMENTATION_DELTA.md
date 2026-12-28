> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# Delta P0 · INTERNAL_REGRESSION_TEST

| Ca nội bộ | Trước | Sau | File chính | Test / bằng chứng | Giới hạn |
|---|---|---|---|---|---|
| AST và tiền điều kiện | PROVEN_ABSENT, lambda x: True bị báo vi phạm | NO_PATTERN_DETECTED, miền đầu vào tự do đi cùng hậu điều kiện hữu ích được chấp nhận | contracts.py, smt_prover.py | test_universal_domain_and_static_blocklist | AST chỉ phát hiện mẫu. Runtime yêu cầu predicate callable |
| Không chạy test | INCOMPLETE nhưng passed=true, PASS_TRIVIAL | passed=false, INCOMPLETE | evidence.py, project_runner.py, server.py | test_inspect_project_flags_trivial_pass | Report cũ có thể thiếu gate |
| Hợp đồng async | NO_CONTRACTS, PASS | UNSUPPORTED, INCOMPLETE dù unit test đạt | smt_prover.py | test_trust_and_async_contract_with_real_test | Chưa mô hình hóa async |
| Thực thi project | Test chạy theo mặc định | Project chưa được tin cậy chỉ phân tích nguồn trong inspect. Fuzz trực tiếp từ chối | trust.py, project_runner.py, server.py, fuzzer.py, js_fuzzer.py, pbt_runner.py, desktop/project_workflow.py | test_trust_and_async_contract_with_real_test | Duyệt đúng thư mục tuyệt đối qua RATTEL_TRUSTED_PROJECT trên máy chủ. Subprocess có quyền của người dùng |
| Fuzz và PBT không có target | passed=true | passed=false | fuzzer.py, pbt_runner.py | test_empty_fuzz_and_pbt | Phạm vi xác minh gồm fixture Python rỗng |
| Hợp đồng trong spec Haness | HTTP trả PASS khi unit test đạt dù ensures trong JSON chưa được đánh giá | INCOMPLETE với SPEC_OBLIGATIONS_NOT_EVALUATED | server.py, haness_be/ns_harness/task_runner.py | test_unchecked_spec_cannot_pass_with_green_tests, test_legacy_or_incomplete_response_cannot_pass | Chưa triển khai đánh giá biểu thức trong spec |
| Hiển thị và lịch sử | Một số consumer suy ra PASS từ boolean hoặc kết quả runner | Dùng quality_gate ở các đường inspect, history và so sánh đã chỉnh | cli.py, desktop/jaika.py, rattel_fe/app.js | py_compile, node --check | Chưa chạy kiểm thử tương tác Desktop/Dashboard trên bản đóng gói |

Fingerprint SHA-256 của manifest là `30270be5abd0d037abff3450216b65b0a5ed68cc78636bab59e42ad5672bd396`. Xem [danh sách file, log và số đo](round_results.json). Toàn bộ ca trên là nội bộ. ADV-01 đến ADV-08 còn NOT_VERIFIED. Các nhánh SSE, dependency error, mức cách ly của toàn bộ host và mọi frontend chưa được kiểm toán độc lập.

## Sau checkpoint · trạng thái đánh giá spec

Phạm vi INTERNAL_REGRESSION_TEST gồm API contract-verify, bản ghi đã lưu và danh sách Lịch sử. Trước thay đổi, fixture có một ensures và unit test đạt đã trả INCOMPLETE, nhưng truy vấn spec_evaluation ở cấp API gây KeyError. Sau thay đổi, cả ba nơi ghi SPEC_OBLIGATIONS_NOT_EVALUATED, một ensures được khai báo và 0 nghĩa vụ được đánh giá. Fixture không khai báo nghĩa vụ trả NO_SPEC_OBLIGATIONS. Hai test mục tiêu trong test_internal_spec_gate và test_contract_verify đạt trong 1,921 giây. Chưa kiểm tra trực tiếp giao diện Jaika.exe trong lượt này.

Checkpoint round_results.json giữ SHA-256 2f94f9b35aac2f254bb2e4e289b6bc3cf37c97872355c09e002601ef2465c4b3. Mức 197,2 MiB là RSS lấy mẫu của lượt checkpoint. Việc cưỡng chế giới hạn RAM cứng chưa được xác minh. Trạng thái ADV-01 đến ADV-08 vẫn là NOT_VERIFIED.
