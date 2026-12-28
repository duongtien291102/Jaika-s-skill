# RATTEL Adversarial Test Corpus (`ADV-01` – `ADV-08`)

Bàn giao nguyên bản bộ kiểm thử adversarial đã dùng trong **Audit Round 1** (remote baseline `origin/*`) kèm phiên bản portable chạy được trên **Windows & Linux**, để Codex tích hợp trực tiếp vào regression suite.

## 1. Nội dung gói

| File / Thư mục | Mô tả |
|---|---|
| `audit_adversarial.py` | **Nguyên bản gốc** đã thực thi trên remote Linux VM (`SHA-256: 0c05ac8cf7298d5ed4ff52e9bba242dd4e5d984827f51233e09b77fa2df233d9`). Giữ nguyên không sửa. |
| `audit_adversarial_portable.py` | Phiên bản cross-platform (Windows/Linux) nhận `--rattel-dir` và `--haness-dir` (hoặc env `RATTEL_DIR`, `HANESS_DIR`). |
| `fixtures/` | Toàn bộ source mẫu / spec mẫu tách riêng cho `ADV-01`, `ADV-02`, `ADV-05`, `ADV-06`, `ADV-07`, `ADV-08`. |
| `baseline_results.json` | Kết quả thực thi gốc ghi nhận từ Round 1 trên `origin/*`. |
| `expected_results.json` | Tiêu chí xác nhận đã sửa lỗi (đã hiệu chỉnh theo Audit Round 2 & Round 3). |
| `requirements.txt` | Python 3.10+ stdlib only (không cần cài package ngoài). |

## 2. Commit hash của phiên bản remote baseline đã kiểm toán

- `rattel_be`: `584d51f68b738b95ea676e19c243bddb43032eb8`
- `rattel_fe`: `f1ee150d9db0d06edcef23d65130f09290493b20`
- `haness_be`: `a29793959aa2c02be62415361484677c051e748a`
- `haness_fe`: `e348eda5141f22c83ea76bea000038368dbf2392`

## 3. Lệnh chạy tái hiện

**Trên Windows (PowerShell):**
```powershell
py audit_adversarial_portable.py --rattel-dir D:\Jaika-s-skill\rattel_be --haness-dir D:\Jaika-s-skill\haness_be --out round_results.json
```

**Trên Linux/macOS:**
```bash
python3 audit_adversarial_portable.py --rattel-dir /path/to/rattel_be --haness-dir /path/to/haness_be --out round_results.json
```

*(Ghi chú: Bản gốc `audit_adversarial.py` giả định có thư mục `audit_ws/rattel_be` và `audit_ws/haness_be` nằm cạnh script.)*

## 4. Mô tả chi tiết từng test (`ADV-01` – `ADV-08`)

### ADV-01 — AST False `PROVEN_ABSENT` & Contract Adequacy
- **Finding ID:** `F-02`, `F-06`
- **Mục đích:** Phát hiện các đường bypass khiến `verify_source_contracts_ast` trả sai `PROVEN_ABSENT`, cũng như kiểm tra các hợp đồng rỗng/sai kiểu.
- **Điều kiện thực thi:** Chỉ cần `rattel_be` (`verify_source_contracts_ast`), không cần mạng hay API key.
- **Input:** 8 snippet trong `fixtures/adv01_ast_bypasses/` (`from_os_import_system.py`, `importlib_socket.py`, `variable_mode_open.py`, `helper_delegation.py`, `dunder_import_subprocess.py`, `os_open_write.py`, `trivial_tautology_contract.py`, `invalid_non_callable_requires.py`).
- **Expected behavior:** 6 bypass không bao giờ được trả `PROVEN_ABSENT` (phải là `VIOLATION` hoặc `UNKNOWN`). `trivial_tautology_contract` phân loại `TAUTOLOGICAL_POSTCONDITION` (không reject máy móc `requires=True` hợp lệ). `invalid_non_callable_requires` phân loại `INVALID_PREDICATE` và `passed=False`.
- **Actual behavior (remote baseline):** Cả 8/8 snippet trả `passed: true, violations: 0`; 6/6 bypass trả `PROVEN_ABSENT`.
- **Tiêu chí đã sửa:** Xem `expected_results.json["ADV-01_ast_false_proven"]`.

### ADV-02 — `ModuleNotFoundError` Masked as `skip` (False `PASS`)
- **Finding ID:** `F-03`
- **Mục đích:** Xác minh lỗi import thiếu module thật trong ứng dụng không bị nhầm với "tool không được cài".
- **Điều kiện thực thi:** `rattel_be` (`inspect_project`).
- **Input:** `fixtures/adv02_modulenotfound/` (`src/app.py` import `missing_pkg_xyz_123`).
- **Expected behavior:** `kind == "fail"`, `passed == False`.
- **Actual behavior (remote baseline):** `exit=1` nhưng `kind: "skip"`, `passed: true`.
- **Tiêu chí đã sửa:** `kind == "fail"` và `passed == False`.

### ADV-03 — `TimeoutExpired` Masked as `skip` (False `PASS`)
- **Finding ID:** `F-03`
- **Mục đích:** Xác minh timeout khi chạy test không bị che giấu thành `skip`/`passed=True`.
- **Điều kiện thực thi:** `rattel_be` (`_run_plan` với `timeout_s=1`).
- **Input:** `[sys.executable, "-c", "import time; time.sleep(5)"]`.
- **Expected behavior:** `kind` là `"fail"` hoặc `"timeout"` và phải làm `inspect_project()["passed"] == False`.
- **Actual behavior (remote baseline):** `kind: "skip"`, `detail: "Timed out after 1s."`.
- **Tiêu chí đã sửa:** Timeout không bao giờ được gộp thành `skip`/`PASS`.

### ADV-04 — Runtime Monitoring Bypass via `os.mkdir`
- **Finding ID:** `F-05`
- **Mục đích:** Kiểm tra `@contract(forbids=("filesystem_write",))` có bắt được `os.mkdir` hay không.
- **Điều kiện thực thi:** `rattel_be` (`contract` decorator) + thư mục tạm.
- **Input:** Hàm gắn `@contract(forbids=("filesystem_write",))` gọi `os.mkdir(marker_dir)`.
- **Expected behavior (đã hiệu chỉnh Round 2):** Audit hook chỉ là **runtime monitoring**, không phải OS security sandbox. Cần chặn `os.mkdir` trong monitoring **và** ghi rõ giới hạn không phải sandbox; với mã untrusted cần OS-level isolation hoặc fail-closed.
- **Actual behavior (remote baseline):** `blocked: false`, `dir_created_on_disk: true`, `result: "NO EXCEPTION"`.
- **Tiêu chí đã sửa:** Không tạo thư mục trên đĩa + tài liệu hóa rõ tầng cô lập.

### ADV-05 — Fuzzer Side-Effect Bypass via Helper Module
- **Finding ID:** `F-05`
- **Mục đích:** Kiểm tra bộ lọc an toàn của `fuzzer.py` khi file đích import hàm side-effect từ module helper cục bộ.
- **Điều kiện thực thi:** `rattel_be` (`fuzz_project`) + thư mục tạm.
- **Input:** `fixtures/adv05_fuzzer_helper/` (`src/helper.py` gọi `os.makedirs`, `src/target.py` gọi `side_effect()`).
- **Expected behavior (đã hiệu chỉnh Round 2):** Không được âm thầm chạy untrusted code ngoài OS sandbox rồi báo `passed=True`. Phải chạy trong OS isolation hoặc fail-closed nếu chưa có `trusted_local` opt-in.
- **Actual behavior (remote baseline):** `passed: true`, `targets_tested: 1`, `dir_created_during_fuzz: true`.
- **Tiêu chí đã sửa:** `dir_created_during_fuzz == False` và từ chối fuzz repo untrusted mặc định.

### ADV-06 — Weak 0-Token AST-Generated Tests Pass Broken Code
- **Finding ID:** `F-07`
- **Mục đích:** Kiểm tra test tự sinh chế độ `ast` có phát hiện được hàm tính sai hoàn toàn hoặc luôn throw hay không.
- **Điều kiện thực thi:** `haness_be` (`build_spec_template`, `generate_spec_tests`).
- **Input:** `fixtures/adv06_weak_ast_target/src/calc.py` (`add` trả `-999999`, `always_crash_value` luôn `raise ValueError`).
- **Expected behavior:** Phải đánh dấu rõ test AST là `SMOKE_ONLY` / `PASS_TRIVIAL` (không tính là functional coverage); test AI/Carbon phải qua quality gate kiểm tra assertion.
- **Actual behavior (remote baseline):** `unittest_rc: 0` (`Ran 4 tests in 0.001s — OK`).
- **Tiêu chí đã sửa:** Gắn nhãn chất lượng rõ ràng, không dùng scaffold smoke test làm bằng chứng đúng nghiệp vụ.

### ADV-07 — `/api/contract-verify` Ignores `spec.ensures` & Missing Source Hashes
- **Finding ID:** `F-04`
- **Mục đích:** Kiểm tra Rattel có đánh giá `spec.ensures` và gắn hash source/test vào evidence report để chống stale evidence hay không.
- **Điều kiện thực thi:** Cả `rattel_be` và `haness_be` (tự tạo HTTP server tạm trên port `0` và gọi `/api/contract-verify` với `session.token`).
- **Input:** `fixtures/adv07_false_ensures/` (`ensures: [{"target": "add", "expr": "result == 999999"}]`).
- **Expected behavior:** Report phải chứa SHA-256 của source/test files (`has_source_hashes_in_report == True`), và spec `ensures` sai không được trả `passed == True`.
- **Actual behavior (remote baseline):** `http_status: 200`, `passed: true`, `spec_hash_matched: true`, `has_source_hashes_in_report: false`.
- **Tiêu chí đã sửa:** Xem `expected_results.json["ADV-07_spec_ensures_ignored_and_no_source_hash"]`.

### ADV-08 — Non-Python / No-Manifest Repo Silently Passes
- **Finding ID:** `F-03`
- **Mục đích:** Kiểm tra thư mục không có test runner manifest nhưng chứa file `.ts` có lệnh nguy hiểm.
- **Điều kiện thực thi:** `rattel_be` (`inspect_project`).
- **Input:** `fixtures/adv08_non_python/index.ts`.
- **Expected behavior:** Không được trả tổng thể `passed == True` khi không có kiểm chứng nào chạy (phải phân biệt `SKIP` / `NOT_VERIFIED` / `PARTIAL`).
- **Actual behavior (remote baseline):** `passed: true`, 1 item `kind: "skip"`.
- **Tiêu chí đã sửa:** Trả trạng thái rõ ràng không gây hiểu nhầm là `PASS`.

## 5. Bảo mật & Vệ sinh dữ liệu

- Không chứa API key, session token, mật khẩu hay thông tin cá nhân nào trong gói zip này.
- Mọi test đều chạy trong `tempfile.TemporaryDirectory()` cô lập và tự dọn sau khi kết thúc.
