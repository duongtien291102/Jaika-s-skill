# Rattel v0.3 — Business & System Verification

**Đề xuất cho architectural review.** Gộp phạm vi Business Verification và System & Resilience Verification trong một sản phẩm. Baseline phát hành giữ ở tag rattel-v0.2.0.

~~~mermaid
flowchart LR
    R[Business Rule Registry] --> S[Business Specification]
    S --> O[Verification Obligations]
    O --> P[Verification Planner]
    P --> A[Execution Adapter Layer]
    T[Trust Policy] --> P
    T --> A
    G[Resource Governor] --> A
    A --> E[Unified Evidence Engine]
    E --> V[Unified Verification Gate]
    V --> C[CLI · API · Desktop · Dashboard · Haness]
~~~

|Khối|Điểm nối v0.2|Phần cần làm|
|---|---|---|
|Registry và spec|haness_be/ns_harness/spec.py đọc TaskSpec; rattel_be/rattel_verify/spec_checks.py đánh giá một tập con nghĩa vụ; contracts.py có requires/ensures|Registry rule/version độc lập và schema declarative. Adapter chuyển hợp đồng hiện có thành nghĩa vụ với provenance; không thêm đường đánh giá Python động.|
|Planner và adapter|project_runner.py dò stack, chạy plan; test_runner_adapter.py phân tích output|Thêm planner trung tâm, phát hiện capability trước khi chạy, chọn adapter theo ngôn ngữ và budget. JSON/SSE chỉ là transport, dùng cùng cách chấm.|
|Foundation|contracts.py, smt_prover.py, fuzzer.py, js_fuzzer.py, witness.py|Giữ semantics đã chốt. Bọc unit, AST, contract, SMT và fuzz thành adapter, không viết lại engine.|
|Business|pbt_runner.run_pbt_file có Hypothesis, seed và timeout|Mở rộng generator, shrinking và replay. Thêm invariant theo state, state machine, oracle độc lập và thư viện scenario tổng hợp.|
|Integration|Haness call_rattel_contract_verify và HTTP backend|Adapter API localhost, policy authorization qua danh tính tổng hợp và quyết định allow/deny, DB tạm, hai dịch vụ stub tối đa cho pilot.|
|Resilience|governor.py đã có Budget, tiến trình con và cancel|Thêm lịch concurrency có seed, mô phỏng lỗi tại seam của fixture, kiểm tra recovery và idempotency qua state/event model dùng chung.|
|Quality|test runner có dữ liệu coverage; evidence có hash|Chuẩn hóa coverage; mutation trên bản sao với operator đơn giản và loại mutant tương đương; performance baseline theo máy và workload.|
|Evidence và gate|evidence.snapshot, identity, gate; history.evidence_state|Schema kết quả versioned, provenance rule–spec–adapter–workload, trạng thái stale và gate thống nhất. Reader v0.2 giữ semantics cũ; dữ liệu thiếu không suy đoán.|

**Vòng đời:** parse và validate spec → lập DAG nghĩa vụ → xác nhận target/fixture và chọn ngân sách → kiểm tra trust trước từng lần dispatch → chạy tuần tự mặc định → lưu bằng chứng theo nghĩa vụ → tính gate → render/replay. Lỗi hệ thống và thiếu năng lực adapter không chuyển thành vi phạm nghiệp vụ.

**Chi phí:** lazy-init theo adapter, chỉ khởi động dịch vụ cần cho fixture. Dùng tối đa một job mặc định. Bounded concurrency trong một scenario không tăng số scenario chạy đồng thời. Chạy ở 2.048 MiB mặc định và tối đa 3.072 MiB chỉ khi operator bật. Không dùng local LLM. [Ngân sách và benchmark](V03_BENCHMARK_PLAN.md)

- **Resource isolation:** đo cây tiến trình và cưỡng chế thời gian, số case, log. Mặc định RSS lấy mẫu. Windows Job Object chỉ nâng thành hard-limit capability khi có kiểm thử allocation và cleanup.
- **Security isolation:** trust gate và runtime monitor không phải sandbox. Adapter nhận cấu hình typed, cấm target production by default, từ chối chạy code không tin cậy thiếu môi trường cô lập. Fault injection chỉ ở seam được fixture khai báo. Không dùng connector production cho pilot.

Xem [spec](V03_BUSINESS_SPEC_DESIGN.md), [interface](V03_ENGINE_INTERFACE.md), [kế hoạch](V03_IMPLEMENTATION_PLAN.md) và [nghiệm thu](V03_ACCEPTANCE_CRITERIA.md).
