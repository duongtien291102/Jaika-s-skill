# Rattel v0.3 · Quyết định kiến trúc

Phê duyệt của Product Owner chốt **Business & System Verification** trong modular monolith Python. Tài liệu này bổ sung [kiến trúc](V03_ARCHITECTURE.md), [cổng nghiệm thu](V03_ACCEPTANCE_CRITERIA.md) và [lộ trình](V03_IMPLEMENTATION_PLAN.md). Các quyết định dưới đây áp dụng khi bản thiết kế cũ diễn đạt khác.

| Quyết định | Cách áp dụng |
|---|---|
| Phạm vi sản phẩm | Pilot DMS tồn kho/đơn hàng với dữ liệu tổng hợp. Sau pilot mới tới chấm công và đặt cơm bệnh viện. HTTP loopback giữa thành phần và SQLite tạm là yêu cầu của mốc tích hợp. JS/TS PBT và DB ngoài SQLite phụ thuộc kết quả đánh giá thêm. |
| Rule và oracle | Rule có ID, version, revision hash, spec hash, provenance và approver. Nghĩa vụ ghim revision. Product Owner hoặc chuyên gia được chỉ định xác nhận oracle. Mapping gắn fixture và mệnh đề với rule. Sửa nội dung đã duyệt thì tăng version và phê duyệt lại. |
| Gate có nghĩa vụ thực sự | PASS yêu cầu ít nhất một nghĩa vụ bắt buộc áp dụng được và mọi nghĩa vụ loại đó có bằng chứng đạt. Vi phạm xác nhận từ nghĩa vụ áp dụng được, kể cả optional, cho FAIL. |
| Phân loại kết quả | Execution status, verdict, evidence type, scope và resource metrics là các trường riêng. Bằng chứng quan sát giữ nguyên cách diễn giải của adapter nguồn. |
| Fingerprint | Context bao gồm nội dung, revision, environment, adapter và profile. Run ID và seed mô tả lần chạy. Kiểm tra checksum và context khi so khớp evidence. Báo cáo v0.2 tiếp tục theo semantics v0.2. |
| Test Protection | Mặc định dùng Structured Test Specification. Tách nguồn oracle và nghĩa vụ; ghim spec, revision và fixture; từ chối mapping thiếu hoặc khác. AI-generated unit test là hướng mở rộng có review và approval. |
| Scenario Discovery | Alpha 1 chỉ phát hiện capability bằng đọc metadata, lập DAG và lập lịch tuần tự. Discovery kịch bản nghiệp vụ và replay động thuộc mốc sau. |
| AI Test Architect | Ranh giới dữ liệu gồm test identity, structured test, nguồn oracle, approval và metadata. Core hoạt động độc lập với AI; Alpha 1 chỉ có kiểu dữ liệu proposal. |
| Quản trị tài nguyên | Job Object Windows sẵn từ Alpha 1. Mặc định 2 GiB, DEEP chủ động chọn 3 GiB; hạ theo RAM khả dụng khi đo được. Phân biệt giới hạn commit, mẫu RSS và cô lập bảo mật của hệ điều hành. Job yêu cầu mà gán thất bại thì chặn dispatch. |

Alpha 1 bàn giao Unified Verification Core và adapter hiện có, dùng một đường xử lý trên CLI, API và SSE. Release v0.2 giữ theo manifest và tag đã phát hành. Nghiệm thu độc lập do Anti thực hiện trên checkpoint bàn giao.
