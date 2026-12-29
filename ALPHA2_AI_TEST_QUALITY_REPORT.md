# Rattel v0.3 Alpha 2 · Chất lượng test và AI

Pure Engine dùng STS đã duyệt và hoàn thành pilot với 0 request AI. AI Assisted lưu đề xuất rule, invariant, scenario, trace hoặc Unit Test. Hybrid chuyển trace được review thành input cho generator cục bộ. Structural validation từ chối trường approval do provider tự khai, tool calls, trường không biết, dữ liệu quá lớn và executable expressions ngoài allowlist.

| Kiểm tra | Kết quả |
|---|---|
| Oracle provenance | Pack được chọn theo approval pin từ cấu hình operator. AI_PROPOSED giữ effective provenance UNCONFIRMED. Công cụ compile đòi pin của draft đã review và xuất STS mới, không ghi đè pack nguồn. Core cần pin riêng cho STS/fixture cuối. |
| Positive vectors | Reference model phải khớp vector có expected thủ công. Model không nhập Python fixture của hệ thống đang kiểm. Mô hình không khớp đưa obligation đến NEEDS_REVIEW. |
| Negative probes | So sai lệch có chủ đích ở đúng assertion và bước. Mỗi STS có tối đa ba biến thể dữ liệu. Pilot bên ngoài STS còn chạy một biến thể code bỏ idempotency bằng runtime thật và replay cùng trace trên tiến trình mới. |
| Coverage | Case distinct, ca sinh, assertion thực đánh giá và biên bắt buộc. All-guards-skipped không đủ floor. Coverage được giới hạn theo plan, chưa có mutation framework hay đo branch coverage cho Alpha 2. |
| Controlled Unit Test | Renderer sinh assertion từ dữ liệu đã review. Fixture có pin thực thi chạy được qua runner Job Object. Ca pass cho OBSERVED_TEST và chưa đủ để cấp PASS nghiệp vụ. |
| Generate Once, Verify Many | Compile cùng draft đã review cho cùng STS/Unit Test và dùng 0 request. Verify pack và replay không đi qua dịch vụ AI. |
| Gemini mock | Đã kiểm tra đếm token đầu vào trước generate, gửi maxOutputTokens, tắt thinking riêng cho model bounded và kiểm tra usage trước khi lưu draft. |
| Gemini live | NOT_VERIFIED · Không có GEMINI_API_KEY trong môi trường kiểm thử. |
| Codex live | BLOCKED cho Alpha 2 · Codex CLI hiện có chưa cung cấp cách áp hạn mức token theo đường này. |

Mặc định 2 request gồm countTokens và generateContent, 8.000 input tokens, 3.000 output tokens, 60 giây cho một lần sinh. Có thể cấu hình trong giới hạn chương trình. Không gửi code dự án hoặc dữ liệu production làm prompt trong công cụ pilot. Khi mạng hoặc backend thiếu báo cáo usage thì draft không được chấp nhận. [Gemini API generation](https://ai.google.dev/api/generate-content), [token counting](https://ai.google.dev/api/tokens).
