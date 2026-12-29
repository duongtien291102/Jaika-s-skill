# DMS Synthetic Pilot · Alpha 2

Năm quy tắc được Product Owner phê duyệt trong phạm vi DMS Synthetic Pilot có mã revision và SHA-256 riêng. [Approval revision](APPROVAL_REVISION.json). Fixture không dùng dữ liệu khách hàng. Số lượng 0, khác payload, rounding, batch atomicity và mã phản hồi của lần hủy lặp vẫn ngoài quyết định duyệt này. Ca hủy lặp xác minh lượng tồn được giải phóng đúng một lần.

Mở PowerShell trong workspace đã checkout. Dùng Python Windows đã cài dependency trong lock. Đặt `$RattelBe` và `$HanessBe` lần lượt tới hai checkout development được ghim trong báo cáo. Đoạn sau chạy pilot đúng, biến thể tổng hợp sai, replay và Haness thật qua HTTP loopback. Haness dùng chế độ demo cho phần sửa mã; Rattel thực hiện kiểm chứng thực tế.

~~~powershell
$env:PYTHONPATH = "$RattelBe;$HanessBe"
$env:PYTHONDONTWRITEBYTECODE = "1"
python examples/v03-alpha-dms/verify_pilot.py --out "$env:TEMP/alpha2-pilot.json"
~~~

Tệp xuất phải chưa tồn tại. Script tạo bản sao tạm, áp pin của fixture đúng đã công bố rồi áp pin riêng trong phiên chạy biến thể kiểm thử. Phiên xác minh không dùng AI. Biến thể bỏ replay thành công qua cùng khóa và phải tạo counterexample tại lần đặt thứ hai. Trạng thái replay khớp trả MATCH ngay cả khi đổi seed.

Có thể gọi `python -m rattel_verify verify-v3 <fixture> --registry registry.json` để xác minh pack đã được operator cấp pin. Đặt `RATTEL_TRUSTED_PROJECT` đúng đường dẫn fixture và `RATTEL_BUSINESS_APPROVALS` là các approval pin phân cách bằng dấu phẩy. Dùng `--replay <evidence-row.json>` trên một row counterexample đã lưu. Haness nhận đường dẫn manifest bên ngoài workspace từ `RATTEL_HANESS_BUSINESS_MANIFEST`; script pilot tạo sẵn manifest tạm để minh họa.

Đường AI tùy chọn `python tools/rattel_alpha2_ai.py propose examples/v03-alpha-dms/AI_CONTEXT.json <draft.json> --mode hybrid` cần GEMINI_API_KEY và backend đã kiểm soát ngân sách. Draft ở trạng thái UNCONFIRMED. Công cụ `compile` chỉ nhận draft digest trong `RATTEL_APPROVED_PROPOSALS`, xuất STS mới hoặc Unit Test dựa trên template khi chỉ định. Reviewer phải duyệt lại pack sau thay đổi rồi cấp approval pin riêng. Unit Test đã render chỉ được dùng qua runner đã trust và có pin thực thi; kết quả Unit Test hiện là evidence quan sát.
