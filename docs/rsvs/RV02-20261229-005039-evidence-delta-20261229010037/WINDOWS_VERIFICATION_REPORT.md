> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# Kiểm tra Windows RV02

EXE 3d732c4d1349f786a1fe5e32625eb784ec7909a419590b6961ac53f4340d335a. Windows Windows-11-10.0.26300-SP0. Profile riêng, chỉ duyệt thư mục demo chứa hợp đồng identity. Không sửa EXE.

- UI Automation chọn demo, chạy Rattel, mở log, vào History và đọc tab Z3. Phản ví dụ x=0, result=0 cho điều kiện result=x+1. Xem ui-proof.txt và history-desktop.txt. Màn hình chạy báo Test FAIL (1/1) dù mục command là PASS. Lỗi phân biệt test với verdict ở desktop/jaika.py. History tách đúng.
- Codex đã đăng nhập và trả phân tích thật về identity. Bước tiếp theo báo name 'project_copy' is not defined. desktop/project_workflow.py có định nghĩa nhưng desktop/jaika.py thiếu import. Sinh test và kiểm tra lại chưa diễn ra. Xem ai-status.txt.
- Dashboard Chromium headless chạy trang thật, Rattel loopback và History. Fixture demo có phản ví dụ, demo2 chứng minh được. Hủy sau 500 ms cho CANCELLED và INCOMPLETE. Watchdog SSE dùng tham số 1,8 giây trong host test thay cho mặc định 600 giây. Test TIMEOUT và gate INCOMPLETE khi proof đạt. Khi có phản ví dụ độc lập, gate FAIL. Test bình thường đạt PASS. Đã mở chi tiết lịch sử. Xem web2.log, web3.log và PNG. Không có bằng chứng thao tác hủy/timeout trên EXE riêng.
- Phạm vi. Dashboard nêu số tiền điều kiện và kết luận. Desktop hiển thị trạng thái và witness. Miền đầu vào, giả định và giới hạn có trong JSON, chưa hiển thị đầy đủ trên hai UI.
- Haness CLI gọi API qua loopback, dùng token tạm. Sau khi bổ sung SystemRoot cho subprocess Windows, cả ba test chạy PASS. Hậu điều kiện sai, hợp đồng đúng, rồi sửa source thành phép trừ lần lượt trả exit 1, 0, 1. Xem integration.json.
