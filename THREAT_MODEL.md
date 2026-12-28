# Threat Model — Jaika (`haness` & `rattel`)

Tài liệu này mô tả **Jaika bảo đảm được gì**, **không bảo đảm được gì**, và **cơ sở tin cậy (Trusted Computing Base — TCB)** của hệ thống, lấy cảm hứng từ cấu trúc `THREAT_MODEL.md` của `anthropics/rattle`.

> **Phạm vi sử dụng:** Jaika được thiết kế cho **môi trường phát triển cục bộ (local-only)** trên máy lập trình viên (`127.0.0.1`). **KHÔNG** phơi các HTTP API server (`:8765`, `:8766`, `:5173`, `:5174`) trực tiếp ra Internet công cộng.

---

## 1. Những gì Jaika **bảo đảm** (khi chạy đúng cấu hình)

- **Chặn thao tác nguy hiểm & lộ secret (0-token):**
  - `haness_be` chặn đường dẫn vượt khỏi `workspace_root`, tệp `.env`/secrets/`.pem`/`.key`, và các lệnh phá hủy (`rm -rf /`, `git reset --hard`, `git push --force`, ...).
  - `rattel_be` che các mẫu secret phổ biến (`PRIVATE KEY`, `sk-...`, `AIza...`, `ghp_...`, `Bearer`, `password/api_key/secret/access_token`) trước khi ghi log/báo cáo vào `~/.rattel/results/`.
  - `Jaika.exe` sidebar từ chối xem trước tệp nhạy cảm (`fail closed` qua `is_sensitive_path()`).
- **Tách biệt quyền giữa người viết Spec và AI:**
  - Khi load `specs/<task_id>.json`, `ActiveScope.from_spec()` khóa `allowed_paths` (gọi `POST /api/scope` bị trả `409 Conflict`).
  - `sandbox.py` từ chối ghi/sửa `test_files`, `forbidden_files`, và symlink.
  - `integrity.py` chụp SHA-256 trước/sau khi AI chạy và phát hiện `added` / `modified` / `deleted`.
  - Nếu AI chạm `forbidden_files`, `task_runner.py` tự rename sang `<name>.ai-modified`, gắn `severity: "critical"` và cảnh báo `DO NOT COMMIT`.
- **An toàn HTTP cục bộ & tiến trình con:**
  - Chỉ reflect `Origin` thuộc allowlist `localhost`/`127.0.0.1`; mọi `POST /api/*` trình duyệt bắt buộc `X-Requested-With: fetch`; drain request body trước khi trả `403`.
  - Endpoint nội bộ `POST /api/contract-verify` yêu cầu `Authorization: Bearer <session.token>` (`hmac.compare_digest`).
  - Chạy test Node trực tiếp qua binary (`node --test ...`, `node_modules/.bin/jest.cmd`, ...), **bỏ qua `npm` wrapper** để tránh `pretest`/`posttest` tự chạy.
  - Truyền env theo **allowlist** (`_SAFE_ENV_KEYS`), loại bỏ `GEMINI_API_KEY`, `GITHUB_TOKEN`, `AWS_*`, `NPM_TOKEN`, `NODE_OPTIONS`, `PYTHONPATH`.

---

## 2. Những gì Jaika **KHÔNG** bảo đảm (Explicit Non-Goals)

- **KHÔNG phải formal verification toán học xuống mã máy như `anthropics/rattle`:**
  - `rattel_be` kiểm chứng bằng **phân tích tĩnh AST**, **runtime `@contract`**, **test gốc của dự án**, và **Auto-Fuzz ngẫu nhiên (0-token)**. Điều này chứng minh *đã phát hiện lỗi hay chưa trên các đầu vào đã chạy*, **không** chứng minh `∀x` (vắng mặt lỗi trên mọi đầu vào có thể xảy ra).
- **KHÔNG chống mã nguồn, dependency hoặc test runner độc hại:**
  - Khi bạn cho phép chạy test của một repo lạ (`node --test`, `jest`, `pytest`, `go test`, ...), code bên trong test và module được import vẫn chạy với quyền user hiện tại (dù env đã được lọc).
- **KHÔNG chống timing / side-channel / resource exhaustion:**
  - Watchdog timeout mặc định là `600s` (SSE) nhưng không giới hạn RAM/CPU ở mức OS sandbox/container.
- **KHÔNG tự rollback đầy đủ khi AI sửa ngoài phạm vi:**
  - `outside_allowed_paths` và `test_files_changed` được báo cáo chi tiết nhưng giữ nguyên để debug; chỉ `forbidden_files_touched` được quarantine sang `.ai-modified`. Người dùng vẫn cần kiểm tra `git status` trước khi commit.
- **KHÔNG bảo vệ chống race từ tiến trình ngoài / hardlink đặc biệt:**
  - Nếu một tiến trình khác sửa file trong lúc `run-task` đang chạy, snapshot SHA-256 có thể báo false positive.
  - Ngoại lệ `%TEMP%` trong `_validate_folder()` trên Windows có rủi ro lý thuyết với hardlink tới file nhạy cảm (yêu cầu quyền cục bộ).

---

## 3. Cơ sở tin cậy (Trusted Computing Base — TCB)

Người dùng cần tin tưởng các thành phần sau:
1. Hệ điều hành Windows/Linux, filesystem, Python runtime (`3.13+`/`3.14+`), Node/test runner đã cài.
2. Mã nguồn `haness_be`, `rattel_be`, `desktop/jaika.py`, `desktop/project_workflow.py` (không bị bên thứ ba sửa đổi).
3. File spec do chính con người viết trong `<workspace>/specs/<task_id>.json`.
4. Nếu dùng chế độ LLM thật: API key `GEMINI_API_KEY` do người dùng cấu hình (gửi qua header `x-goog-api-key`, không nằm trên URL).
5. Quyền ACL thư mục người dùng bảo vệ `~/.rattel/session.token`, `~/.rattel/results/`, `~/.harness/results/`.

---

## 4. Quy tắc kiểm tra trước khi dùng cho dự án mới

1. Chỉ chạy `run-task` / `project-inspect` trên repository bạn tin tưởng.
2. Kiểm tra `git status` và `git diff` sau mỗi lượt chạy AI (đặc biệt khi thấy `severity: "critical"` hoặc file `*.ai-modified`).
3. Với thay đổi nhạy cảm (auth, thanh toán, DB schema), giữ con người viết spec & review diff trước khi merge.
