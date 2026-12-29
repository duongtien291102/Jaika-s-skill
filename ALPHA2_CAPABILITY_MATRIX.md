# Rattel v0.3 Alpha 2 · Ma trận capability

| Capability | Alpha 2 | Kết quả đủ điều kiện |
|---|---|---|
| Alpha 1 registry/SMT/legacy | Dùng lại registry v1, đọc báo cáo cũ, formal evidence giữ scope Alpha 1 | FORMAL_PROOF hoặc FORMAL_COUNTEREXAMPLE theo chính sách Alpha 1. |
| PBT và stateful | Python tổng hợp, input domain dữ liệu, biên, Hypothesis, shrinking, trace nhiều bước, invariant theo Rule ID | BOUNDED_TEST hoặc BOUNDED_COUNTEREXAMPLE có scope, approval, quality và replay phù hợp. |
| Reference model | Bộ biểu thức JSON có kiểu và allowlist, ghim expected vectors | Sai model/coverage giữ NEEDS_REVIEW hoặc INCOMPLETE tùy nguyên nhân. |
| Discovery | Tám mẫu scenario, fixture đã trust và được ghim, có thể thiếu oracle | OBSERVED_TEST, không nhận VIOLATED. |
| Replay | Evidence row đã lưu, khớp hash/context, trace compact | MATCH, MISMATCH, STALE hoặc trạng thái execution tương ứng. Một lượt replay riêng không cấp PASS. |
| Quality | Positive/negative controls và coverage floor, có biến thể code tổng hợp ngoài engine | Chấm đúng assertion và bước; timeout/crash không được tính là phát hiện đúng. |
| Haness | Manifest bên ngoài vùng sửa, kiểm tra protected files và report snapshot qua HTTP loopback | Giữ gate và execution trong báo cáo, fail closed khi report thiếu hoặc không hợp lệ. |
| AI | Gemini bounded đã test mock, live NOT_VERIFIED; Codex generation BLOCKED; Pure Engine không cần AI | Proposal chỉ UNCONFIRMED cho tới review thực tế. |
| Resource | Windows Job Object, mặc định 2 GiB, DEEP 3 GiB opt-in, timeout, hủy, cleanup, seed, wall/case/step caps | Giới hạn committed memory phân biệt với sampled RSS. |
| Domain ngoài pilot và GUI | Template/thiết kế cho domain tiếp theo. Alpha 2 xác minh trên CLI, HTTP, SSE và consumer Haness | Chưa có Windows GUI build hay nghiệm thu cho domain ngoài pilot. |
