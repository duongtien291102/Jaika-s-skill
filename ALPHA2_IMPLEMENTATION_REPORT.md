# Rattel v0.3 Alpha 2 · Báo cáo triển khai

Alpha 2 triển khai kiểm chứng nghiệp vụ có giới hạn trên nền Alpha 1 đã được Anti nghiệm thu với điều kiện. Phạm vi runtime là fixture Python tổng hợp đã được cấp pin trên Windows. [Pilot và lệnh tái hiện](examples/v03-alpha-dms/README.md).

| Phạm vi | Triển khai |
|---|---|
| Preflight F-A1-02 | `rattel_verify/governor.py` và `alpha/worker.py` truyền lỗi child bắt buộc lên execution status. MemoryError do bridge/fuzzer gửi với exit đã quy ước đi vào RESOURCE_LIMIT, child lỗi khác đi vào ERROR. Formal evidence chỉ hợp lệ ở adapter SMT. |
| A2-00 | Registry v2 thêm STS, vẫn đọc registry v1. Oracle/model, test cases, policy và executable fixture có hash. Operator cấp approval pin từ ngoài payload đề xuất. |
| A2-01 đến A2-05 | Hypothesis sinh case và chuỗi action. Structured expressions kiểm tra invariant. Reference model tính expected từ STS độc lập với Python fixture. Scenario templates có thể chạy discovery chỉ quan sát. Lưu counterexample có Rule ID, assertion, bước, expected/actual, trace và scope. Replay chạy cùng context trong worker mới, kể cả sang lượt mới. |
| A2-07 | Positive vectors và tối đa ba negative probes được ghim trong STS. Coverage floor tính case distinct, case sinh và mức áp dụng invariant. Haness chặn thay đổi protected manifest và chỉ chấp nhận gate hợp lệ từ báo cáo Rattel có snapshot khớp. |
| A2-06 | Pure Engine, AI Assisted và Hybrid. Tool AI tạo draft STS hoặc Unit Test dạng dữ liệu, yêu cầu review rồi mới render/compile. Verify lại pack không cần provider. [Báo cáo chất lượng](ALPHA2_AI_TEST_QUALITY_REPORT.md). |
| A2-08 | Suite Windows, fixture đúng/sai, CLI/HTTP/SSE, Haness và bằng chứng Job Object. [Báo cáo kiểm chứng](ALPHA2_VERIFICATION_REPORT.md). |

## Phạm vi Product Owner phê duyệt

| ID | Quy tắc pilot |
|---|---|
| `inventory.nonnegative@1` | Tồn khả dụng không âm trong mô hình cấm bán âm. |
| `inventory.available@1` | Đặt hàng không vượt tồn khả dụng. |
| `inventory.reject.no_effect@1` | Đặt thất bại giữ nguyên state nghiệp vụ liên quan. |
| `inventory.reserve.idempotency@1` | Cùng khóa và payload sau thành công trả kết quả cũ và không trừ tồn lần nữa. |
| `inventory.cancel.once@1` | Hủy hợp lệ trả về tồn đúng lượng đã giữ, chỉ một lần. |

[Approval revision 1 và fingerprint từng rule](examples/v03-alpha-dms/APPROVAL_REVISION.json). Các kiểm tra về lượng tồn và state chỉ dùng projection đã được duyệt. Số lượng 0, khác payload, chính sách rounding, batch atomicity và mã phản hồi hủy lặp vẫn cần quyết định riêng. Phạm vi này chỉ áp dụng cho DMS Synthetic Pilot.

## Ranh giới còn lại

- Job Object quản lý tài nguyên và vòng đời cây tiến trình. Worker Core không import fixture, bridge tách stdout thông thường khỏi kênh dữ liệu. Mã đã trust chạy dưới quyền tài khoản hiện tại; cùng quyền có thể truy cập tài nguyên hệ điều hành. Cấp approval pin là quyết định của operator, chưa có hệ thống danh tính hoặc chữ ký reviewer.
- Proof vẫn thuộc tập con Z3 của Alpha 1. Evidence bounded phản ánh số ca, các bước, invariant và projection đã kiểm. Counterexample chưa replay được ở lại dưới dạng UNCONFIRMED_FINDING, chặn PASS ở nghĩa vụ bắt buộc.
- Replay ưu tiên giữ trace đúng và khớp context. Trần trace marshal là 5 KiB để vừa request worker, witness đã lọc tới 16 KiB mỗi nghĩa vụ, quota witness toàn lượt 512 KiB. Artifact đầu ra được ghi qua đường dẫn explicit, không ghi đè dữ liệu đã có ở các lệnh xuất pilot/proposal; chưa có service lưu giữ và retention cho toàn repo.
- Scenario catalog có tám mẫu; ngoài năm quy tắc đã duyệt, các mẫu chỉ là dữ liệu đề xuất. Chấm công, đặt cơm bệnh viện, target HTTP/DB nghiệp vụ, concurrency và recovery chưa có runtime nghiệm thu ở mốc này.
- Đường Gemini live chưa được xác minh do thiếu credential. Codex CLI bị chặn ở Alpha 2 vì đường hiện có chưa áp được token cap cần thiết. Không có dependency hay provider framework mới.
