# Jaika-s-skill — Nhánh `rattel_be`

Backend kiểm chứng hợp đồng kiểu **Rattle** (`@contract(requires, ensures, forbids)`) + bộ phân tích tĩnh AST chứng minh không gian âm (*Negative-Space Software*) + HTTP JSON API server (`:8765`) cho giao diện Web Dashboard ở nhánh `rattel_fe`.

## Thành phần chính
- `rattel_verify/contracts.py`: Decorator `@contract`, kiểm tra runtime qua `sys.addaudithook` + `ContextVar`, bộ phân tích tĩnh `verify_source_contracts_ast` và chống xóa hợp đồng `check_contract_regression`.
- `rattel_verify/server.py`: API server stdlib Python (`ThreadingHTTPServer`, CORS bật sẵn) ở cổng `8765`:
  - `GET /api/health`
  - `GET /api/presets`
  - `POST /api/verify-snippet` *(chỉ phân tích AST an toàn, không `exec` code tùy ý từ HTTP)*
  - `POST /api/scan-workspace`
- `.agents/`: gồm skill `rattel-contracts`, subagent `rattel-prover` và `Stop` hook tự động kiểm tra AST.
- `examples/safe_wallet.py`: Ví dụ sổ cái thuần khiết được chứng minh không gọi mạng, subprocess, ghi file hay `eval`.

## Cách chạy (Windows `D:\` & Linux)
```powershell
git clone -b rattel_be https://github.com/duongtien291102/Jaika-s-skill.git D:\Jaika-rattel-be
cd D:\Jaika-rattel-be

# Chạy minh họa 0 token
python -m rattel_verify demo

# Kiểm tra hợp đồng toàn bộ thư mục
python -m rattel_verify check examples/safe_wallet.py

# Khởi động API cho nhánh rattel_fe
python -m rattel_verify serve --port 8765

# Chạy bộ test
python -m unittest discover -s tests -v
```
