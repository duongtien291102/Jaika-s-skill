# Rattel v0.3 Alpha 1 · Triển khai

Alpha 1 triển khai Unified Verification Core dùng chung cho CLI, HTTP và SSE. Kiến trúc và các mốc kế tiếp được chốt trong [ADR](V03_ARCHITECTURE_DECISIONS.md).

| Mã | Kết quả | Điểm kiểm tra trong Rattel BE |
|---|---|---|
| A1-01 | Registry JSON v1, rule ID/version, revision hash ghim trong nghĩa vụ, xuất xứ và approval, hash đặc tả, phạm vi và điều kiện. | `rattel_verify/alpha/schema.py` · `validate`, `mapping_valid` |
| A1-02 | Nghĩa vụ có required/optional, applicability và reason, capability, fixture, oracle, dependency và ngân sách. | `schema.py` · `validate` |
| A1-03 | Gate tách kết quả nghiệp vụ khỏi lỗi hệ thống. Vi phạm chính thức từ nghĩa vụ optional đi vào gate. | `core.py` · `gate`, `qualifies` |
| A1-04 | Adapter gọi AST/contracts, Z3, unittest và fuzzing hiện có. Evidence tách scope, execution, verdict và resource metrics. | `adapters.py` · `FoundationAdapter`; `worker.py` · `dispatch` |
| A1-05 | Discovery đọc metadata; planner kiểm tra DAG và chạy tuần tự; engine nạp khi dispatch trong worker. | `core.py` · `prepare`, `run`; `runner.py` |
| A1-06 | Evidence v2 băm inputs, dependency/environment, rule/spec/oracle, adapter, context và từng artifact. Run ID và seed lưu riêng. | `core.py` · `authentic`, `run`; reader v0.2 giữ nguyên |
| A1-07 | Windows Job Object trên worker/cây con, capping commit, timeout, cancellation, cleanup và lỗi gán fail-closed. | `windows_job.py` · `Job`; `runner.py` · `execute` |
| A1-08 | Chính sách synthetic, runtime opt-in theo đường dẫn và ghim hash mã thực thi đã duyệt, policy chặn capability ngoài danh sách, giới hạn dữ liệu và lọc witness. | `core.py`, `schema.py`, `adapters.py` |
| A1-09 | Kiểu dữ liệu proposal và structured test kèm provenance, approval và generation metadata. | `proposals.py` · `StructuredTest`, `TestProposal` |

## Đường chạy

Registry, đặc tả, oracle và fixture được đọc từ đường dẫn tương đối. Core kiểm tra revision, mapping và dependency, chụp hash đầu vào, phát hiện capability, cấp ngân sách rồi chuyển việc cho worker. Worker Windows chỉ nhận request sau khi được gán Job. Core đối chiếu lại context, đóng dấu evidence và trả gate. HTTP/SSE dùng POST guard sẵn có. SSE phát `job`, `started`, `obligation`, `done` hoặc `error`, hỗ trợ hủy qua `POST /api/cancel` với `job_id`.

Scope formal hiện áp dụng cho mệnh đề `@contract` được Z3 hỗ trợ, với oracle khớp mệnh đề và fixture. Nếu assumptions/exceptions có nội dung bổ sung thì Alpha 1 yêu cầu review, vì adapter chưa chứng minh các ràng buộc đó. AST, unittest và fuzz cung cấp quan sát có giới hạn. Công việc cần bản ổn định của oracle độc lập, shrinking và replay động đi theo [lộ trình](V03_IMPLEMENTATION_PLAN.md).

## Giới hạn còn mở

- Anti cần nghiệm thu độc lập. Không có kết luận mới cho ADV-01–08 từ lượt Alpha 1. Corpus kiểm toán được giữ ở revision cũ.
- Approval là metadata của operator. Hệ thống chưa có chữ ký, phân quyền duyệt, ledger xuyên phiên cho cặp ID/version hoặc xác thực danh tính domain expert. Hash chỉ kiểm tra nội dung và mức phù hợp của evidence. Bài mẫu dùng người duyệt tổng hợp.
- Trust là chính sách ứng dụng. Worker dự án được duyệt vẫn chạy với quyền tài khoản hiện tại và có thể thực hiện IO của chính mã đó. Job Object giới hạn tài nguyên cây tiến trình, chưa có cô lập bảo mật hệ điều hành để chạy mã lạ.
- Stale được xác định theo ảnh chụp trước/sau và so khớp checksum/context. Các thay đổi được hoàn tác giữa hai lần đọc, phụ thuộc ngoài inventory hoặc bộ thư viện được thay byte mà giữ nguyên version nằm ngoài cam kết hiện tại.
- Các API v3 xuất JSON hoặc SSE. History v0.3, GUI/Desktop, Dashboard, Haness, HTTP loopback/SQLite như target tích hợp, production DMS và Alpha 2 vẫn thuộc mốc sau. HTTP loopback đã dùng ở đây để kiểm tra transport của Core.
- Giới hạn Windows được kiểm chứng với runtime và cấu hình ghi trong báo cáo. Workload yêu cầu Job bị chặn khi khả năng này không có. Cấu hình trên môi trường Windows khác cần được kiểm chứng khi triển khai.
