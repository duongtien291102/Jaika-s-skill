# Kế hoạch v0.3

|Mốc|Phạm vi|Regression và bằng chứng bắt buộc|
|---|---|---|
|Alpha 1|Schema Obligation + Evidence, planner, nền tảng v0.2 ở dạng adapter, registry/spec tối thiểu, profile budget/trust|Golden reports v0.2, parity CLI/API/SSE, canary stale, thiếu dependency, timeout và cancel tiến trình con. Manifest evidence per obligation.|
|Alpha 2|Hypothesis, invariant function/object/collection, stateful model, oracle độc lập, scenario DMS/chấm công/đặt cơm|Fixture đúng vs mutant, replay seed/sequence, shrinking, oracle đối chứng và bảng nhầm lẫn.|
|Alpha 3|API loopback, DB SQLite tạm, quyền allow/deny theo matrix độc lập, hai stub giao tiếp qua contract|Stub lỗi schema, transaction rơi giữa chừng, record mồ côi, deny phải không để lại side effect; báo riêng dependency/fixture lỗi.|
|Alpha 4|Concurrency có lịch tái lập, fault injection tại seam, recovery và idempotency|Lịch 2–4 worker trong một scenario, retry/restart, log state trước/sau; chứng minh fixture rollback và không còn subprocess.|
|Beta|Python mutation chọn lọc, coverage, performance, product integration|Golden matrix trên CLI/API/Desktop/Dashboard/Haness; đo resource và overhead với engine không được dùng; không coi coverage là correctness.|
|RC|Independent Acceptance Audit|Freeze nguồn, lock, binary, suite và baseline; chạy fixture đúng/lỗi độc lập, đối chiếu expected và thực nhận. Chỉ chốt scope có evidence.|

## Dependency proposal

- Giữ môi trường Python 3.13 và lock v0.2 cho giai đoạn thiết kế. Dùng tiếp Z3, psutil, Hypothesis. Ưu tiên stdlib cho HTTP/loopback, SQLite tạm, JSON và worker nhỏ. Không cài mới trong lượt này.
- JS/TS PBT và công cụ mutation chuyên dụng là dependency tùy chọn sau spike: so sánh khả năng seed/replay, cold-start, peak RSS, license và output. V0.3 có thể giữ JS/TS ở Unit + Fuzz nếu spike vượt ngân sách.
- DB ngoài SQLite, microservice stack đầy đủ và hard limit Windows nằm sau bằng chứng pilot. Cài dependency theo từng adapter và profile.

## Cần Product Owner duyệt

1. Chọn DMS tồn kho/đơn hàng làm pilot và chỉ định người duyệt rule/oracle độc lập cho từng domain.
2. Chốt ranh giới bắt buộc của gate và chính sách nếu engine hoặc monitor không sẵn sàng.
3. Chốt SQLite + HTTP loopback là nghiệm thu tối thiểu, JS/TS PBT và DB ngoài SQLite là phần có điều kiện.
4. Chốt ngân sách theo profile, phương pháp đo và mức regression performance sau khi lấy baseline.
5. Chốt ranh giới lưu state/witness và môi trường nào được phép chạy fixture fault, recovery hoặc concurrency.
