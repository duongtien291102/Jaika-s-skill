> Jaika · Rattel v0.2.0 · APPROVED_WITH_LIMITATIONS · [Windows](https://github.com/duongtien291102/Jaika-s-skill/releases/tag/rattel-v0.2.0) · [Hướng dẫn](USER_GUIDE.md) · [Giới hạn](KNOWN_LIMITATIONS.md)
> Các thao tác chạy test chỉ áp dụng sau khi người vận hành đã duyệt đúng thư mục. Dùng hướng dẫn RC ở gốc cho các trạng thái mới.

# Jaika cho Windows

Mở [Jaika.exe](USER_GUIDE.md), chọn thư mục dự án hoặc dùng bài mẫu, rồi chọn một trong ba chế độ.

| Chế độ | Thao tác | Kết quả |
| --- | --- | --- |
| Haness | Nhập yêu cầu sửa mã, bấm **Chạy Haness**. | Codex tạo bản sửa. Chỉ những file thay đổi được ghi vào thư mục riêng trong `%LOCALAPPDATA%\Jaika\runs`. Bấm **Xem diff Haness**. |
| Rattel (mặc định) | Bấm **Chạy Rattel**. | Chạy kiểm chứng và bộ test trực tiếp tại thư mục đã chọn. Bấm **Xem log Rattel**. |
| Haness + Rattel | Bấm **Chạy 8 bước**. | Dự án riêng chạy trên bản sao: kiểm tra → Codex sửa → kiểm tra lại → so sánh log và diff. Với bài mẫu có thể chọn Demo hoặc Codex. |

Giải nén toàn bộ [ZIP portable](https://github.com/duongtien291102/Jaika-s-skill/releases/tag/rattel-v0.2.0) trước khi mở EXE. Giữ thư mục `_internal` cạnh file chạy. Chế độ dùng Codex cần Codex CLI đã đăng nhập. Rattel dùng lịch sử trong `%USERPROFILE%\.rattel\results`. Các bộ test của dự án cần có toolchain và dependency tương ứng.

Để đóng gói lại từ mã nguồn trên Windows x64, dùng Python 3.13, cài `PySide6-Essentials` và `pyinstaller`, sau đó chạy `desktop\build.ps1 -Python <đường-dẫn-python.exe>`.

## Bản web Haness → Rattel

Từ PowerShell tại thư mục này, chạy một lệnh để xem Rattel bắt lỗi giảm giá 150%, rồi kiểm tra lại sau khi sửa:

```powershell
.\start-demo.ps1
```

Cần Python 3.12 trở lên và các cổng local 5173, 5174, 8765, 8766 còn trống. Demo dùng thư viện chuẩn Python và mô phỏng Carbon/Hydrogen trên máy, không cần API key hay cài npm.

### Chạy 8 bước

Lệnh trên mở dashboard Haness và chạy một lượt Demo. Trong mục **Kiểm tra và sửa lỗi giảm giá**, chọn **Demo**, **AI thật · Codex CLI** hoặc **AI thật · Gemini API** rồi bấm **Chạy 8 bước** để bắt đầu lại với một bản sao mới.

1. Đọc yêu cầu và tạo workspace riêng trong `.demo-runs`.
2. Đọc spec, xác định file được sửa và ghi nhận trạng thái các file.
3. Rattel chạy unittest lần đầu.
4. Đọc log để xác định `test_reject_over_100` đang FAIL.
5. Demo áp dụng bản sửa mẫu. Ở chế độ AI thật, Haness gửi mã nguồn, giới hạn sửa và log FAIL cho Gemini để lập kế hoạch, sửa code và chạy kiểm tra cục bộ.
6. Đối chiếu các file đã thay đổi với phạm vi trong spec.
7. Rattel đối chiếu spec và chạy lại cùng bộ test.
8. So sánh kết quả của chính test đã lỗi. Dashboard chỉ báo PASS khi có log đạt.

**Codex CLI** dùng phiên đăng nhập trên máy. Kiểm tra bằng `codex login status`. Ở bước 5, Codex đọc mã mẫu và log lỗi, đề xuất điều kiện kiểm tra phần trăm. Haness áp dụng trên bản sao, rồi Rattel chạy lại test.
 
**Gemini API** dùng khóa `GEMINI_API_KEY` trong môi trường của tiến trình chạy script và có thể phát sinh phí. Sau khi đặt khóa, khởi động lại script. Mặc định launcher dùng `gemini-4-carbon` lập kế hoạch và `gemini-4-neon` viết code. Có thể đặt `NS_CARBON_MODEL` và `NS_HYDROGEN_MODEL` trước khi khởi động để chọn model tài khoản của bạn có quyền gọi.

Mở **Quét Workspace → Lịch sử** trên [Rattel](http://127.0.0.1:5174) để mở log và so sánh hai lượt. Báo cáo đầu là `fail.json`, báo cáo sau là `after.json`, và lượt đạt còn lưu `pass.json` cạnh workspace. Nhấn **Ctrl+C** ở PowerShell để dừng. Dùng `.\start-demo.ps1 -CheckOnly` để kiểm tra demo rồi tự đóng bốn máy chủ.

### Các thành phần

| Thư mục | Vai trò |
| --- | --- |
| [haness_be](haness_be/) và [haness_fe](haness_fe/) | Chạy tác vụ theo spec, theo dõi phạm vi sửa đổi và gửi yêu cầu kiểm chứng. |
| [rattel_be](rattel_be/) và [rattel_fe](rattel_fe/) | Kiểm tra dự án và hiển thị báo cáo. Khi offline, trình duyệt chỉ dò mẫu văn bản trên đoạn code đang xem và hiển thị **Test chưa chạy**. |
| [negative-space-thingking](negative-space-thingking/) | Skill và CLI giúp khai báo ranh giới cho tác vụ. |
| [phonebox](phonebox/docs/README.vi.md) | Dự án độc lập để dùng điện thoại làm bảng điều khiển máy tính. |





## Chứng minh Z3

Ở thư mục gốc Jaika, chạy `py -m pip install "./rattel_be[smt]"` để dùng Z3 khi phát triển và đóng gói. Cài `./rattel_be` để dùng cấu hình cơ bản. Jaika.exe portable mang theo thư viện Z3.

Trong app, chọn **Bài mẫu Z3 → Chạy Rattel → Xem log Rattel → Chứng minh Z3**. Hàm `clamp_percent` vượt qua test mẫu nhưng vi phạm hậu điều kiện tại `percent = 101`. Lịch sử lưu trạng thái test, trạng thái từng hàm, dòng mã và giá trị phản ví dụ.

Z3 xử lý tập con hàm Python thuần có hợp đồng và tham số nguyên/Boolean. Số thực Python, phép chia `/` sinh float và vòng lặp nằm ngoài phạm vi. `UNSUPPORTED` biểu thị cú pháp hoặc kiểu ngoài phạm vi, `UNVERIFIED` biểu thị thiếu kết luận. Khi thiếu solver, báo cáo ghi `UNAVAILABLE`.

Bộ đối chứng `rattel_be/tests/test_smt_semantics.py` so sánh kết quả và lỗi chia cho 0 với Python trên 294 tổ hợp cố định. Mốc tham khảo trên máy Windows build với Z3 5.5.0: trung vị 3,38 ms cho một lần `prove_source_smt` trên `examples/z3-counterexample/limit.py` (30 lần sau một lần làm nóng, gồm parse và solve, không gồm GUI hoặc chạy test).

## Quy trình Haness trong Jaika.exe

Chọn thư mục dự án, bấm **Haness** rồi chọn **Pipeline · Build → Test → ZIP**. **Thiết lập / lưu mẫu** lưu tên, hai lệnh Windows và đường dẫn đầu ra riêng cho dự án. Lệnh chạy trong bản sao cục bộ của thư mục đã chọn, dùng toolchain trên máy. Chọn thư mục sản phẩm như `dist` để đóng gói riêng bản build. Giá trị `.` đóng gói nội dung bản làm việc sau test.

**Chạy pipeline** thực hiện bốn bước tuần tự. Lỗi ở bất kỳ bước nào sẽ dừng lượt đó. Trong **Lịch sử Haness**, chọn lượt, chọn từng bước để xem lệnh, thời gian và log; **Mở thư mục ZIP** dẫn tới gói của lượt thành công. **Dùng lại pipeline** nạp lại cấu hình đã chạy.

Để lưu một tác vụ AI, chọn **Codex · yêu cầu mới**, nhập yêu cầu rồi bấm **Thiết lập / lưu mẫu**. Có thể đặt tên, model và mẫu đường dẫn cho các file được sửa, ví dụ `src/*.py;tools/*.py`. Chọn lại tên mẫu rồi bấm **Chạy Haness**. Mẫu được lưu theo thư mục dự án trong cài đặt Jaika của người dùng.
