# Jaika-s-skill — Nhánh `haness_fe`

Web Dashboard theo dõi **Gemini Carbon + Gemini Hydrogen Token Ledger**, mô phỏng vòng lặp tự sửa lỗi / escalation và kiểm thử **Negative Space Firewall (0-token)**, viết bằng Vanilla HTML5 / CSS / JavaScript (không cần cài `npm`).

## Chạy cục bộ (Windows `D:\` & Linux)
1. Bật backend ở nhánh `haness_be`:
   ```powershell
   cd D:\Jaika-haness-be
   python -m ns_harness serve --port 8766
   ```
2. Phục vụ giao diện từ nhánh `haness_fe`:
   ```powershell
   git clone -b haness_fe https://github.com/duongtien291102/Jaika-s-skill.git D:\Jaika-haness-fe
   cd D:\Jaika-haness-fe
   python -m http.server 5173
   ```
3. Mở trình duyệt tới `http://127.0.0.1:5173`. *(Nếu chưa bật backend, giao diện tự chạy chế độ **Offline Simulation** đầy đủ tính năng!)*
