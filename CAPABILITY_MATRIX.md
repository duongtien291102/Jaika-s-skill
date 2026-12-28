# Phạm vi kiểm chứng v0.2

|Khả năng|Hỗ trợ và điều kiện|
|---|---|
|Nhận diện stack và runner|Nhận diện dự án từ manifest và file. Python, JS/TS, Go, Rust và .NET có đường tích hợp test tương ứng tùy runner, toolchain và dependency.|
|Phân tích tĩnh và runtime contracts|AST rà mẫu ở Python. Trạng thái UNKNOWN hoặc NO_PATTERN_DETECTED thể hiện giới hạn phân tích. Runtime decorator và audit hook giám sát hành vi được hỗ trợ.|
|SMT và contract adequacy|Z3 kiểm tra một tập con mô hình Python, chủ yếu int/bool và dạng trả về đã hỗ trợ. Phát hiện một số hợp đồng rỗng hoặc tautology.|
|Phản ví dụ và replay|Lưu witness, giả định và giới hạn. Replay chỉ trong phạm vi được hỗ trợ và khi được cấp trust phù hợp.|
|Unit test, fuzz và PBT|Test runner có verdict riêng. Fuzz Python/JS trong phạm vi discovery và cấu hình. Hypothesis có runner Python riêng, chưa là nghĩa vụ bắt buộc trong mọi pipeline.|
|Spec Haness|API kiểm tra tập con biểu thức và hàm số nguyên được hỗ trợ. Nghĩa vụ ngoài phạm vi được báo rõ.|
|Evidence và lịch sử|Snapshot, SHA-256 theo file, phát hiện thay đổi source/test/spec, log và trạng thái tách theo engine.|
|Trust và tài nguyên|Trust theo đúng thư mục. Giám sát timeout, hủy và RSS trong các đường thực thi được hỗ trợ.|
|Rattel + AI|Provider đã cấu hình đề xuất dữ liệu cho test Python. Kiểm tra đề xuất trên bản sao và lưu diff, không tự nâng thành bằng chứng nghiệp vụ.|
|Desktop, Dashboard và Haness|Windows x64, dashboard qua HTTP/SSE và API tích hợp Haness. Chỉ các fixture được ghi trong evidence đã được nghiệm thu.|
|RSVS|Regression và corpus bảo toàn riêng. Đọc kết luận kiểm toán theo checkpoint, không gộp mọi kết quả thành một lượt ADV toàn bộ.|
