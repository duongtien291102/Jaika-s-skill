# Jaika-s-skill — Nhánh `rattel_fe`

Web Dashboard kiểm chứng hợp đồng kiểu **Rattle** và hiển thị **Negative-Space Capability Proof Matrix** (`network`, `subprocess`, `filesystem_write`, `eval`), viết bằng Vanilla HTML5 / CSS / JavaScript (không cần cài `npm`).

## Chạy cục bộ (Windows `D:\` & Linux)
1. Bật backend ở nhánh `rattel_be`:
   ```powershell
   cd D:\Jaika-rattel-be
   python -m rattel_verify serve --port 8765
   ```
2. Phục vụ giao diện từ nhánh `rattel_fe`:
   ```powershell
   git clone -b rattel_fe https://github.com/duongtien291102/Jaika-s-skill.git D:\Jaika-rattel-fe
   cd D:\Jaika-rattel-fe
   python -m http.server 5174
   ```
3. Mở trình duyệt tới `http://127.0.0.1:5174`. *(Nếu backend chưa bật, giao diện tự chuyển sang chế độ **Offline Browser AST Fallback** để bạn thử ngay!)*
