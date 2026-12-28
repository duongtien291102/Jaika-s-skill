# Jaika Windows · Hướng dẫn v0.2

1. Lấy [Windows x64](https://github.com/duongtien291102/Jaika-s-skill/releases/tag/rattel-v0.2.0), đối chiếu checksum bằng `Get-FileHash ./Jaika-Windows-x64.zip -Algorithm SHA256` và giải nén toàn bộ gói. Mở Jaika.exe cùng thư mục _internal.
2. Dùng fixture cục bộ được duyệt. Khi cần chạy test, đặt `$env:RATTEL_TRUSTED_PROJECT = (Resolve-Path 'D:/duong-dan-du-an').Path` trong PowerShell trước khi mở EXE hay backend. Khởi động lại qua cùng cửa sổ nếu đổi thư mục được phép chạy. Chọn đúng thư mục trong Jaika.
3. Bấm **Rattel · Cục bộ** rồi **Chạy Rattel**. Xem riêng Test, Z3, Contract, Fuzz/PBT và Gate. Dùng **Hủy lượt chạy**, **Xem log Rattel** và tab **Chứng minh Z3** trong lịch sử. Nhãn STALE báo source, test hoặc spec đã đổi.
4. **Rattel + AI** cần provider có quyền và cấu hình riêng. Nhập cấu hình trong app hoặc dùng Codex CLI đã đăng nhập. Kiểm tra diff và quyết định trên bản sao. **Haness** có luồng tác vụ riêng và tích hợp kiểm chứng spec.
5. Với workspace được ghép từ manifest, tạo venv bằng desktop/setup-rc.ps1. Dùng interpreter của venv chạy `-m rattel_verify inspect <folder> --json` hoặc `-m rattel_verify serve --host 127.0.0.1 --port 8765`. Phục vụ `rattel_fe` ở cổng 5174 để dùng Dashboard. Lịch sử mặc định ở `%USERPROFILE%/.rattel/results`.

## Tái tạo source đúng phiên bản

Checkout tag rattel-v0.2.0 làm thư mục workspace. Giữ thư mục `desktop`, `tools`, `examples` và `skills`. Checkout từng component ở đúng thư mục và full SHA trong [release manifest](RELEASE_MANIFEST_V0.2.json); mỗi thư mục là một checkout riêng từ cùng remote. Để tái tạo fingerprint byte-level trên Windows, dùng cách checkout phù hợp từng component và kiểm tra theo [danh sách SHA-256](SNAPSHOT_FILES_V0.2.json). Các tệp runtime phía workspace đã được giữ byte gốc trong Git. Tạo môi trường test/build mới; không ghi đè bản Windows phân phối.
