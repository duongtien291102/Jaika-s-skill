> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# Windows · kiểm thử chức năng

Bản đóng gói cuối [local path]

1. Chọn demo từ danh sách gần đây. Chạy suite thật. Khi hàm identity trả x nhưng hậu điều kiện đòi x+1, nhãn Test PASS (1/1), Z3 COUNTEREXAMPLE, Gate FAIL. History hiển thị CURRENT, báo cáo trước khi sửa fixture ghi STALE. Đọc được x=0, result=0, postcondition, miền int, giả định, solver sat và giới hạn. Xem [nhãn](raw/final-badge.log), [lịch sử](raw/final-history.log), [scope](raw/final-scope.log).
2. EXE QUICK chạy fixture đợi 30 giây. Hủy qua nút và chạy lại hết ngân sách task 20 giây. Hai lượt đều gate INCOMPLETE. Xem [cancel](raw/rc-cancel.log), [timeout](raw/rc-timeout.log).
3. Hai lượt thật Codex trên fixture synthetic. Có triage khi hợp đồng sai. Trước 1/1, sau 1/4 có ba lỗi nên REJECTED. Với identity đúng, 1/1 lên 6/6 nên ACCEPTED. Phân tích trên bản sao và ghi decision, diff, report. Không còn thư mục review và test sinh chưa được chép vào source. ACCEPTED chỉ là kết quả chạy đề xuất, functional_evidence=false. [Accepted](raw/ACCEPTED/decision.json) · [Rejected](raw/REJECTED/decision.json). Test lỗi provider, timeout, hủy dùng unit test, chưa đo hủy giữa một lượt provider thật. Reply muộn bị bỏ qua, request bên nhà cung cấp có thể tiếp tục đến deadline.
4. Dashboard headless Chromium dùng HTTP/SSE thật. Scope và witness, proof đạt, cancel, timeout, History. Watchdog test dùng 1,8s. Khi proof đạt và test đạt nhưng fuzz không có target, Gate PASS đi kèm Fuzz INCOMPLETE. Gate chỉ đánh giá nghĩa vụ cấu hình. Cần Anti kiểm tra chính sách nếu muốn fuzz là điều kiện bắt buộc. Lượt dashboard phụ đầu chậm hơn ngưỡng harness 9s. Chạy lại với thời gian chờ UI 25,5s thành công, giữ nguyên timeout của backend. [Log](raw/dashboard.log) · [Phản ví dụ](raw/ce-final.log).
5. CLI inspect trên demo3 exit 1, test PASS và gate FAIL. Haness CLI verify-spec dùng HTTP thật, ba lượt exit 1,0,1. Có thêm kiểm tra tính cũ của evidence [EV-01](raw/ev07.json). Không chạy Haness AI sửa mã dự án người dùng.
