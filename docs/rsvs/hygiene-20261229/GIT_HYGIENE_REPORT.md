> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# JAIKA — GIT HYGIENE REPORT

## 1. Trạng thái từng repository

| Repository | `.gitignore` | Tracked files | Bad tracked | Working tree | Ghi chú |
|---|---|---:|---:|---|---|
| `rattel_be` | Có | 51 | 0 | Sạch | Ổn định |
| `rattel_fe` | **Thiếu** | 4 | 0 | Sạch | Nên thêm `.gitignore` cơ bản |
| `haness_be` | Có | 36 | 0 | Sạch | Ổn định |
| `haness_fe` | **Thiếu** | 4 | 0 | Sạch | Nên thêm `.gitignore` cơ bản |
| `negative-space-thingking` | Có | 9 | 0 | Sạch | Ổn định |
| `phonebox` | Có | 2,249 | **2** | Sạch | 2 file `coverage.cobertura.xml` (`13.06 MB` × 2) đang được track |
| `adversarial-corpus` | **Thiếu** | 24 | 0 | `?? __pycache__/` | Nên thêm `__pycache__/` và `*.py[cod]` nếu PO cho phép sửa nhánh này |

## 2. File không nên commit / Đề xuất `.gitignore`

- **Root `[local path]`:** hiện chỉ có `/.demo-runs/`. Đề xuất bổ sung (trên nhánh cleanup sau v0.2):
  ```gitignore
  /.demo-runs/
  /.hypothesis/
  /release-desktop/
  __pycache__/
  *.py[cod]
  .pytest_cache/
  ```
- **`rattel_fe/.gitignore` & `haness_fe/.gitignore`:** thêm `.DS_Store`, `Thumbs.db`, `*.log`, `node_modules/`.
- **`phonebox` (cleanup branch riêng, KHÔNG sửa lịch sử Git):** đề xuất untrack `coverage/agent/coverage.cobertura.xml` và `coverage/agent/c1db8b92-73fd-470f-b843-d48c69e87ec0/coverage.cobertura.xml`, đồng thời thêm `coverage/` vào `phonebox/.gitignore`.

## 3. Secret Scan

- Không phát hiện credential, API key, token hay file `.env` mới nào trong danh sách tracked/dirty hiện tại.
