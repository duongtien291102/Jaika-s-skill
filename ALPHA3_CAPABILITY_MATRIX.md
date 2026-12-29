# Rattel v0.3 Alpha 3 · Ma trận capability

| Scope hoặc capability | Trạng thái triển khai/kiểm chứng | Điều kiện và giới hạn |
|---|---|---|
| LOCAL_PRIVATE | Mặc định ở Core; integration bị chặn | AI provider đã nối phải có mode và context cho phép. Không coi đây là OS sandbox cho arbitrary legacy executable. |
| SYNTHETIC_TEST | Chạy fixture Rattel sở hữu đã ghim | Service loopback và SQLite tạm trong worker. Môi trường dự án và credential thật nằm ngoài scope. |
| AI_ASSISTED | Guard context được kiểm bằng mock | Gemini live NOT_VERIFIED; Codex generation BLOCKED. |
| OBSERVED_API_BEHAVIOR | Kiểm chứng trên fixture ở các ca HTTP, authorization và cross-service | Scope chỉ gồm request, response và projections của trace tổng hợp. Để cấp bounded evidence cần oracle và controls. |
| SYNTHETIC_DATA_INTEGRITY | Kiểm chứng trên SQLite tạm và projections của pilot | Ràng buộc mô hình và business invariant đủ điều kiện trong phạm vi tổng hợp. |
| ACTUAL_DATABASE_INTEGRITY_NOT_VERIFIED | Luôn báo với database hiện hữu | API và SQLite tạm không xác minh database service hoặc production. |
| Replay | MATCH trên fixture sai trong lượt mới | Kiểm tra context, mode, oracle và witness. |
| Windows Job Object | Kiểm thử timeout, hủy và cleanup bằng fixture | Không áp quyền cô lập OS filesystem/network cho executable tùy ý. |
| .NET / Node.js / Laravel / Go | CONFIG_EXAMPLE | Chưa có execution VERIFIED từng stack. |
| OpenAPI và project executable adapter | NOT_VERIFIED | Chưa bật adapter mở rộng ngoài fixture sở hữu bởi Rattel. |
| Alpha 4 | Ngoài phạm vi | Fault injection nâng cao, concurrency và crash recovery giữ nguyên lộ trình. |
