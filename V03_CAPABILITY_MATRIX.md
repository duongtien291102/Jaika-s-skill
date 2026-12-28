# Capability matrix — mục tiêu v0.3

|Nhóm|Baseline v0.2|Pilot và mốc dự kiến|Ngoài cam kết ban đầu|
|---|---|---|---|
|Foundation|Unit nhiều runner, AST/runtime Python, SMT tập con, fuzz Python/JS|Alpha 1: adapter hóa kết quả hiện có, thêm plan và obligation|Không mở rộng SMT sang float, async hoặc toàn bộ Python|
|Business|PBT Python riêng, spec số nguyên giới hạn|Alpha 2: Hypothesis trước; invariant hàm, object, collection; stateful; reference model và scenario cho 3 domain|JS/TS PBT chỉ sau spike; reference model cần duyệt|
|Integration|HTTP xác minh spec Haness|Alpha 3: HTTP loopback và SQLite file tạm, policy role + resource, hai stub|Production DB, OAuth live, cluster nhiều dịch vụ|
|Resilience|Timeout/cancel một số đường, lấy mẫu RSS|Alpha 4: concurrency có trace, seam injection, restart và replay idempotency|Không kiểm chứng lịch thực thi mọi khả năng, lỗi hạ tầng thật|
|Quality|Coverage từng runner và log|Beta: Python mutation chọn lọc, line/branch nếu collector hỗ trợ, performance trên fixture ổn định|Không cam kết mọi ngôn ngữ, không coi mutant equivalent chưa phân loại là survive|
|Tài nguyên|hard_memory_limit=false, psutil RSS mẫu|2–3 GiB theo profile, lazy adapter, job tuần tự, evidence có quota|Hard memory limit chỉ thêm nếu có proof test Windows. Không có local LLM.|

Đây là kế hoạch, không phải kết quả có sẵn. Bảng nghiệm thu RC phải ghi hỗ trợ thật theo adapter, toolchain và loại fixture.
