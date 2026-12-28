# Business Specification v0.3 — thiết kế đề xuất

Registry giữ rule ID không tái sử dụng, version, domain, mô tả kiểm duyệt, owner role và provenance. Business Specification tham chiếu rule version bất biến, ghi định nghĩa input domain, pre-state, operation hoặc trace, expected outcome/post-state, invariant, dependency và classification required/optional. Policy chỉ khai báo quyết định mong đợi allow/deny đối với chủ thể tổng hợp.

|Khối|Trường tối thiểu|Ví dụ khái niệm|
|---|---|---|
|Rule|id, version, owner, source_ref, statement|inventory.available.nonnegative@1|
|Spec|schema_version, spec_id, rule_ref, domain, fixture, methods|Đơn 2 sản phẩm, tồn 1, phải từ chối và giữ nguyên tồn|
|Scenario|initial_state, ordered operations, actor, expected observations, clock/seed|Tạo đơn, yêu cầu lại cùng khóa, tồn chỉ trừ một lần|
|Oracle|type, version, independent provenance, accepted inputs|Bảng nghiệp vụ được review hoặc reference implementation riêng|
|Obligation|id, rule_ref, method, required, profile, limit, fixture_ref|Check invariant sau từng transition|

Hash canonical spec dùng khóa sắp xếp và schema version; đồng thời giữ hash file gốc để phát hiện byte drift. Hash oracle, fixture và adapter khác nhau. Không nạp biểu thức như Python eval. Tận dụng AST allowlist của Haness cho tập con đã hỗ trợ; mở thêm biểu thức bằng parser và evaluator whitelist đã review.

Quản lý version: đổi meaning thì tạo version mới, không ghi đè baseline. Khi spec hoặc input đổi, đánh stale. Phân biệt verified specification, inferred observation và human review pending. Nếu quy tắc chấm công hoặc suất ăn chưa được domain owner duyệt, chỉ dùng fixture tổng hợp và ghi rõ hạn chế.
