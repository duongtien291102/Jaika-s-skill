# Jaika-s-skill — Nhánh `rattel_be`

Backend kiểm chứng hợp đồng kiểu **Rattle** (`@contract(requires, ensures, forbids)`) + bộ phân tích tĩnh AST chứng minh không gian âm + **trình quét dự án đa ngôn ngữ (Node/Go/Rust/Python/.NET)** + **che secret tự động** + **lưu lịch sử kiểm chứng `~/.rattel/results/`** + HTTP JSON API server (`:8765`).

## Thành phần chính
- `rattel_verify/contracts.py`: Decorator `@contract`, kiểm tra runtime qua `sys.addaudithook` + `ContextVar`, bộ phân tích tĩnh `verify_source_contracts_ast` và chống xóa hợp đồng `check_contract_regression`.
- `rattel_verify/project_runner.py`: *(kế thừa từ bản Rattel TypeScript)* Tự nhận diện & chạy test cho **Node (`npm`/`pnpm`/`yarn`), Go, Cargo, Python (`unittest`), .NET (`dotnet test`)**, bỏ qua thư mục nhiễu và tự tách biến môi trường nhạy cảm.
- `rattel_verify/security.py`: *(kế thừa & nâng cấp)* Che secret trước khi ghi log/gửi AI (`PRIVATE KEY`, `sk-...`, `AIza...`, `ghp_/gho_...`, `Bearer`, `password/api_key/secret/access_token`) và loại trừ file nhạy cảm (`firebase_config`, `service_account`, `credentials`, `.env`).
- `rattel_verify/history.py`: *(kế thừa)* Lưu báo cáo vào `~/.rattel/results/<timestamp>.json` và tạo khóa khử trùng lặp chuẩn Unicode NFC.
- `rattel_verify/server.py`: API server stdlib Python (`:8765`) có header bảo mật (`X-Frame-Options: DENY`, `nosniff`, `no-store`, giới hạn body 256 KB):
  - `GET /api/health`
  - `GET /api/presets`
  - `GET /api/history`
  - `POST /api/verify-snippet`
  - `POST /api/scan-workspace`
  - `POST /api/project-inspect`
- `Rattel.cmd`: File chạy nhanh 1-click trên Windows.

## Cách chạy (Windows `D:\` & Linux)
```powershell
git clone -b rattel_be https://github.com/duongtien291102/Jaika-s-skill.git D:\Jaika-rattel-be
cd D:\Jaika-rattel-be

# Chạy minh họa 0 token
python -m rattel_verify demo

# Kiểm tra hợp đồng toàn bộ thư mục
python -m rattel_verify check examples/safe_wallet.py

# Quét dự án đa ngôn ngữ, che secret và chạy test
python -m rattel_verify inspect D:\MyProject

# Xem lịch sử các lần kiểm chứng gần nhất
python -m rattel_verify history

# Khởi động API cho nhánh rattel_fe (hoặc double-click Rattel.cmd trên Windows)
python -m rattel_verify serve --port 8765

# Chạy toàn bộ test
python -m unittest discover -s tests -v
```
