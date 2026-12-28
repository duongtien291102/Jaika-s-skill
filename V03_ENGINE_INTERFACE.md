# Engine interface v0.3 — hợp đồng đề xuất

|Bước|Input|Output và điều kiện|
|---|---|---|
|discover|Project snapshot, adapter catalog và profile|Danh sách capability theo stack/version. Chỉ đọc; không tự import project hay cài dependency.|
|plan|Spec đã validate, registry version, capabilities, trust context, budget|DAG nghĩa vụ, reason nếu thiếu support; không dispatch obligation khi prereq không đạt.|
|execute|Một obligation, adapter version, fixture handle, giới hạn thời gian/log/RSS và cancel|Verdict, timings, exit reason, resource metrics, artifacts đã lọc. Adapter không gọi gate và không tự nâng quyền.|
|replay|Evidence ID, spec/source/dependency hash, seed hoặc trace, fixture đã duyệt|MATCH, MISMATCH, STALE hoặc UNSUPPORTED. Replay yêu cầu trust mới.|
|finalize|Kết quả có provenance, required/optional, trạng thái input freshness|Unified Evidence Engine lưu per obligation; Unified Gate đánh giá required và tóm tắt optional riêng.|

Obligation có id ổn định, rule_id + version, method, capability, fixture, dependencies, required, resource profile và expected. Evidence lưu run id, adapter/version, hashes, verdict, reason, elapsed, peak_sampled_rss_bytes (nullable), hard_memory_limit, replay descriptor, redacted witness hoặc diff và artifact checksum. Kiểu dữ liệu nested có giới hạn kích thước. Export schema có version riêng.

Verdict đề xuất: VERIFIED, VIOLATED, NOT_RUN, UNSUPPORTED, STALE, CANCELLED, TIMEOUT, RESOURCE_LIMIT, ERROR. Chỉ VIOLATED dựa trên chứng cứ chống lại spec; lỗi runner tách riêng. Required chưa VERIFIED ngăn gate PASS. Engine từng phần không giả claim coverage hoàn chỉnh. Báo cáo v0.2 đọc bằng adapter và đánh nhãn legacy khi thiếu ID hoặc hash.

Reuse project_runner/test_runner_adapter, pbt_runner, witness, governor, trust và evidence trước khi thêm adapter chuyên biệt. Transport HTTP/SSE và Desktop chỉ gọi planner/dispatch, không tự định nghĩa gate.
