# Rattel v0.3 Alpha 3 · Báo cáo triển khai

Alpha 3 giữ Registry, STS, planner, oracle/reference, replay, Evidence v2 và gate từ Alpha 2. Implementation bắt đầu bằng guard đọc đầu vào và tối thiểu hóa evidence. Các adapter được triển khai trong phạm vi fixture tổng hợp do Rattel sở hữu, với giới hạn bên dưới.

| Thành phần | Đã triển khai |
|---|---|
| Trust và Privacy Guard | `security.py` kiểm tra đường dẫn, loại file nhạy cảm trước khi đọc, kiểm tra link/junction, lọc canary và DSN trong output. `alpha/core.py` ghi privacy mode vào context, mặc định LOCAL_PRIVATE. Integration chỉ dispatch khi SYNTHETIC_TEST và fixture được ghim. |
| STS v2 | `alpha/business_spec.py` mở rộng bindings trong cùng schema. V1 vẫn dùng đường hiện hành. Các adapter tích hợp dùng chung evaluator, controls, assertions và cross-run replay. |
| HTTP | `alpha/integration.py` dùng endpoint handle được tạo từ service fixture sở hữu bởi Rattel. Cố định loopback/method/path, giới hạn request/response, không follow redirect. Kiểm tra shape response và projection state. Adapter trả observations để Core đối chiếu oracle. |
| Data Integrity | `alpha/synthetic_data.py` chỉ tạo SQLite tạm từ projection tổng hợp đã lọc, kiểm tra integrity/FK và đối chiếu với reference. Không nhận đường dẫn hoặc connection string database service. |
| Authorization và cross-service | Fixture actor/operator, observer và tenant-b có token phiên riêng. Deny/allow sai có đối chứng. Service thứ hai gọi primary qua loopback, các yêu cầu tiêu thụ chung quota. Có đối chứng mismatch và thiếu dependency setup. |
| Haness và AI | Haness giữ gate đầy đủ, chuyển privacy mode, kiểm input snapshot và chấp nhận evidence mới theo capability. Snapshot và đọc tool loại file nhạy cảm. Đường AI chọn context được ghim rõ, mặc định không gửi provider. Pure Engine pilot dùng 0 cuộc gọi AI. |
| Onboarding | .NET, Node.js, Laravel và Go ở trạng thái CONFIG_EXAMPLE. [Pilot và cấu hình](examples/v03-alpha3-dms/README.md). |

Pilot dùng lại năm Rule ID DMS đã duyệt. Bản ghi binding riêng ghim hash revision Alpha 2. Authorization và cross-service là đối chứng kỹ thuật tổng hợp, chưa được cấp vai trò oracle nghiệp vụ mới cho DMS. Evidence tách OBSERVED_API_BEHAVIOR, SYNTHETIC_DATA_INTEGRITY và ACTUAL_DATABASE_INTEGRITY_NOT_VERIFIED.

## Giới hạn và việc chưa đóng

- Runtime chỉ chạy fixture HTTP đã rà soát và sở hữu bởi Rattel. Adapter tổng quát cho executable dự án cần cơ chế xác minh cô lập filesystem/network. Job Object quản lý tài nguyên và tiến trình, chính sách application-level bảo vệ các điểm vào đã kết nối. Chưa có chứng nhận cô lập OS cho mã tùy ý.
- API fixture hỗ trợ schema JSON cố định và binding actions được review. OpenAPI discovery/importer, schema tùy ý và hỗ trợ thực tế bốn stack vẫn chưa được verify. Cross-service thiếu dependency được kiểm thử ở setup; chưa có degrade oracle cho mọi dependency.
- Kiểm tra no-effect chỉ xét projection được khai báo. SQLite kiểm tra fixture của Rattel, không suy ra toàn vẹn database hiện hữu. Các adapter cơ sở dữ liệu production không thuộc mốc này.
- Data Privacy Guard đã dùng ở các đường tích hợp, snapshot/đọc được nối và các đường proposal/provider đã rà soát. Chưa có bằng chứng bao phủ mọi executable legacy, cache/export và toàn bộ 12 kênh leakage theo corpus. Không cấp trạng thái nghiệm thu độc lập trong khi còn thiếu bằng chứng này.
- Alpha 2 giữ nguyên các giới hạn đã ghi: năm hidden DMS cases chưa xác minh, DMS-PUB-05/06 ngoài approved oracle, Gemini live NOT_VERIFIED, Codex live generation BLOCKED, F-A2-01 P2 theo local trust model và mutation framework thuộc Beta.
