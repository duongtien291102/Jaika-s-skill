> Jaika · Rattel v0.2.0 · APPROVED_WITH_LIMITATIONS · [Windows](https://github.com/duongtien291102/Jaika-s-skill/releases/tag/rattel-v0.2.0) · [Hướng dẫn](../USER_GUIDE.md) · [Giới hạn](../KNOWN_LIMITATIONS.md)
> Các thao tác chạy test chỉ áp dụng sau khi người vận hành đã duyệt đúng thư mục. Dùng hướng dẫn RC ở gốc cho các trạng thái mới.

# Hướng dẫn sử dụng Jaika (`rattel_be` + `haness_be`)

## 1. Pipeline này làm gì?

Jaika giúp bạn **thả bất kỳ thư mục dự án mã nguồn nào vào** (TS/JS, React Native, Python, Go, .NET, Rust) để:
- Tự nhận diện ngôn ngữ, framework và công cụ test.
- Chạy test hiện có một cách an toàn (không tự chạy `npm install`, không chạy `pretest`/`posttest` của `npm`, lọc sạch API key/secret khỏi môi trường con).
- Nếu là dự án Python có `@contract`, kiểm tra tĩnh AST, chứng minh toán học `∀x` bằng Z3 (cho hàm số nguyên/bool) và chạy Auto-Fuzz 0-token.
- Nếu dự án chưa có test (Python hoặc JS/TS), hỗ trợ sinh file test mẫu (AST 0-token hoặc LLM Carbon) và đặt vào đúng thư mục mà test runner của dự án tự nhặt.
- Xuất báo cáo trung thực kèm **mức độ bao phủ** (`PASS_STRONG`, `PASS_PARTIAL`, `PASS_TRIVIAL`, `FAIL`).

---

## 2. Yêu cầu môi trường

| Thành phần | Bắt buộc? | Ghi chú |
| :--- | :--- | :--- |
| **Python 3.11+** | Bắt buộc | Trên Windows nếu `python` mở Microsoft Store, dùng `py`. |
| **`z3-solver`** | Tùy chọn | Dùng cho chứng minh toán học `∀x` (`smt_prover.py`). Thiếu vẫn chạy bình thường, chỉ bỏ qua Z3. |
| **Node.js** | Cho JS/TS/React Native | Khuyến nghị Node 21+ (hỗ trợ `node --test` glob). Dự án cần có sẵn `node_modules/.bin/<runner>`. |
| **Go** | Cho repo Go | `go test ./...`. |
| **.NET SDK** | Cho repo .NET | `dotnet test --no-restore` (cần restore sẵn `project.assets.json`). |
| **Rust (`cargo`)** | Cho repo Rust | `cargo test --offline`. |

Kiểm tra nhanh những gì server đang có bằng `GET http://127.0.0.1:8765/api/health` (xem trường `runtime`).

---

## 3. Cách chạy

### 3.1 Khởi động Web UI (cục bộ)

```powershell
# Terminal 1 — Rattle Backend (:8765)
cd D:\Jaika-s-skill\rattel_be
py -m rattel_verify serve --port 8765

# Terminal 2 — Rattle Frontend (:5174)
cd D:\Jaika-s-skill\rattel_fe
py -m http.server 5174
```

Mở trình duyệt tại `http://127.0.0.1:5174`.
- Tab **Phân tích đoạn mã**: kiểm tra AST, `@contract`, chứng minh Z3 `∀x`, và test preset.
- Tab **Quét Workspace**: chọn thư mục dự án → bấm **Chạy Inspect + Test** (stream SSE trực tiếp có heartbeat 5s, watchdog 600s, và nút **Hủy**).

Kiểm tra nhanh server đang sống (hot conformance):
```powershell
py D:\Jaika-s-skill\rattel_be\scripts\hot_conformance.py --rattel-url http://127.0.0.1:8765
```

### 3.2 Gọi qua HTTP API

```powershell
curl -N -X POST http://127.0.0.1:8765/api/project-inspect-stream `
  -H "Origin: http://127.0.0.1:5174" `
  -H "X-Requested-With: fetch" `
  -H "Content-Type: application/json" `
  -d '{"folder":"D:\\Office\\hhuy_mobile","run_tests":true,"run_fuzz":false}'
```

*Lưu ý:* Mọi `POST /api/*` từ trình duyệt đều bắt buộc header `X-Requested-With: fetch`. Server chỉ bind `127.0.0.1` — **không** phơi trực tiếp ra Internet.

### 3.3 Gọi qua Python / CLI (`haness_be`)

```powershell
# Khởi tạo spec cho dự án
cd D:\Jaika-s-skill\haness_be
py -m ns_harness init-spec --workspace D:\MyProject --task-id my_task

# Chạy pipeline Spec -> AI -> Integrity -> Rattle Verify
py -m ns_harness run-task --spec my_task --workspace D:\MyProject --demo --format jsonl
```

---

## 4. Ba chế độ sử dụng

1. **`inspect-only` (`rattel_be`):** Chỉ đọc mã và chạy bộ test có sẵn + AST `@contract` + Z3 + Auto-Fuzz. **0 LLM token, không sửa mã nguồn.**
2. **`generate AST` (`haness_be/ns_harness/test_gen.py`, `mode="ast"`):** Quét hàm public bằng AST (Python) hoặc regex (JS/TS), sinh file test scaffold vào đúng thư mục test của dự án và khóa vào `spec.test_files`. **0 LLM token.**
3. **`generate carbon` (`mode="carbon"`):** Dùng LLM (`GEMINI_API_KEY`) sinh test có assertion thực tế, đi qua quality gate (chặn `expect(true).toBe(true)`, `test.skip`, lỗi cú pháp) trước khi ghi file. Nếu thiếu key hoặc lỗi, tự fallback về `ast_fallback`.

---

## 5. Ý nghĩa các Verdict & `verification_level`

| Nhãn | Ý nghĩa |
| :--- | :--- |
| **`FAIL`** | Có ít nhất một test fail, vi phạm `@contract`, hoặc phản ví dụ `COUNTEREXAMPLE` thật từ Z3/Auto-Fuzz. |
| **`PROVEN_ALL_X`** | *(Z3)* Đã chứng minh toán học `requires ⇒ ensures` đúng cho **mọi** đầu vào thỏa `requires` (trong tập con `int`/`bool`). |
| **`PASS_STRONG`** | Tất cả test pass, **0** integrity warning, và có độ phủ thực sự (coverage `TOTAL > 0%` hoặc đủ cả `@contract` + test + fuzz). |
| **`PASS_PARTIAL`** | Test pass nhưng chưa có coverage (`coverage: null`) hoặc thiếu một lớp kiểm chứng (ví dụ 0 `@contract`, Auto-Fuzz bị skip). |
| **`PASS_TRIVIAL`** | **Không phải bằng chứng code đúng!** Báo cáo xanh nhưng có `0 @contract`, `0 test pass`, không fuzz (hoặc coverage `TOTAL == 0%`). |
| **`UNVERIFIED`** | Z3 trả `unknown`/timeout — tự fallback về test và fuzzing. |
| **`UNSUPPORTED`** | Ngoài phạm vi engine (ví dụ hàm có `float`, vòng lặp, hoặc contract tầm thường). Không bao giờ bị gộp vào `PROVEN_ALL_X`. |

---

## 6. Giải thích các cảnh báo quan trọng

- **`likely_flake: true`**: Test Jest fail có kèm thông báo timeout (`Exceeded timeout` / `Timeout` / `canceled`) hoặc `exit_code == 124`. Pipeline **không tự retry** để tránh che bug thật — bạn nên chạy lại khi máy rảnh để xác nhận.
- **`needs_install: true`**: Dự án có khai test runner trong `package.json` hoặc `requirements.txt` nhưng chưa cài binary (`node_modules/.bin/jest` hoặc `pytest`). Pipeline **không tự chạy `npm install` / `pip install`** vì lý do an toàn.
- **`float_semantics` (`UNSUPPORTED`)**: Hàm dùng `float`. `z3.Real` là số thực toán học, không mô hình hóa sai số làm tròn IEEE-754, `NaN`, `Inf` — nên Z3 từ chối chứng minh thay vì báo đúng giả.
- **`trivial_contract` / `trivial_ensures` / `trivial_requires_false` (`UNSUPPORTED`)**: Contract dạng `requires=True, ensures=True` hoặc `requires=False` không chứng minh được gì nên bị chặn trước khi gọi Z3.
- **`integrity_warnings`**: Phát hiện mẫu lách luật như `assert True`, `except: pass` trần (bỏ qua typed `except OSError: pass`), hoặc `@unittest.skip` / `@pytest.mark.skip`.

---

## 7. Giới hạn đã biết

- **`mode="ast"`** chỉ tạo test scaffold (kiểm tra gọi được / không crash ở input biên), **chưa** tự suy luận assertion nghiệp vụ.
- **`mode="carbon"`** cần biến môi trường `GEMINI_API_KEY`; chưa kiểm chứng live trên `hhuy_mobile` khi máy chưa có key, và chưa hỗ trợ Go/.NET.
- **Rust**: chưa chạy kiểm thử E2E trên máy test do thiếu `cargo`.
- **Coverage**: đã hỗ trợ Python (`pytest-cov` JSON), Jest/Vitest (`json-summary`), và Go (`-coverprofile` / `coverage: X%`). **.NET** hiện có thể báo `line-rate=0` trên project chỉ có test (`PASS_TRIVIAL`, đang điều tra ở Việc 16).
- **Không tự rollback toàn bộ** khi AI sửa ngoài `allowed_paths`; chỉ quarantine file thuộc `forbidden_files_touched` sang `*.ai-modified`. Hãy kiểm tra `git status` sau mỗi lượt chạy AI.

### Sinh test AST & khai spec cho Go / .NET

| Ngôn ngữ | Detect | Chạy test | Sinh test AST | Coverage |
| :--- | :---: | :---: | :---: | :---: |
| **Python** | ✅ | ✅ (0 → 20) | ✅ | ✅ |
| **TS / JS** | ✅ | ✅ | ✅ | ✅ |
| **React Native (`hhuy_mobile`)** | ✅ | ✅ (196/196, `PASS_STRONG`) | ✅ (196 → 198) | ✅ (`83.58%`) |
| **Go** | ✅ | ✅ (2 → 5) | ✅ (`<name>_test.go`) | ✅ (`PASS_STRONG`) |
| **.NET (xUnit)** | ✅ (`has_tests=true`) | ✅ (2 → 5) | ✅ (`<Name>AutoTests.cs`) | ⚠ `line-rate=0` trên test-only csproj |
| **Rust** | ✅ (unit test) | ⚠ thiếu `cargo` | ❌ | ❌ |

- **Đường dẫn & cú pháp scaffold:**
  - **Go:** đặt cùng thư mục source (`<spec_id>_test.go`), `func TestAuto_<Name>(t *testing.T) { _ = <Name>(zero-values) }`.
  - **.NET:** đặt cùng project source (`<spec_id>AutoTests.cs`), `[Fact] public void Test_<i>_<Name>() { var _ = ...; Assert.True(true); }` (hoặc `[Test]` / `Assert.Pass()` với NUnit).
  - Cả hai đều chỉ là **smoke call** (không assert logic nghiệp vụ).
- **Lưu ý khi khai `specs/<task_id>.json` cho Go / .NET:**
  - Do test file nằm cùng thư mục với source, `spec.py` hiện từ chối `allowed_paths` wildcard trùng `test_files`. Hãy liệt kê từng file nguồn cụ thể:
    ```json
    {
      "allowed_paths": ["src/math.go", "src/util.go"],
      "test_files": ["src/math_test.go", "src/util_test.go"]
    }
    ```
  - Đang xem xét cải thiện UX cho wildcard cùng thư mục (Việc 17).

---

## 8. Ví dụ kết quả thật trên `D:\Office\hhuy_mobile` (React Native / Jest)

```json
{
  "passed": true,
  "verification_level": "PASS_STRONG",
  "test_result": {
    "runner": "jest",
    "total": 196,
    "passed": 196,
    "failed": 0,
    "skipped": 0,
    "errors": 0,
    "duration_ms": 8245,
    "coverage": {
      "TOTAL": 83.58,
      "files_count": 47
    },
    "parsed_ok": true,
    "likely_flake": false
  }
}
```

- Stack detect: `language="ts"`, `framework="react-native"`, `test_runner="jest"`, `package_manager="npm"`, `needs_install=false`.
- Chạy `jest.cmd --maxWorkers=2 --coverage` qua `rattel_be`: ổn định `196/196` tests, `31/31` suites trong ~`5–9.5s`.

---

## 9. Cách đọc báo cáo

Các lượt chạy qua `rattel_be` được lưu tại `~/.rattel/results/<timestamp_ms>.json`. Các trường chính:
- `passed`: `true` nếu không có item `kind="fail"`.
- `verification_level`: đọc trường này **trước** `passed` để tránh nhầm `PASS_TRIVIAL` với `PASS_STRONG`.
- `coverage_warnings`: lý do cụ thể nếu mức xác minh chưa đạt `PASS_STRONG`.
- `items[]`: từng cổng kiểm chứng (`scope`: `command` | `contract` | `integrity` | `z3` | `fuzz`).
  - Với `scope="command"`, đọc `item.test_result` để lấy `total`, `passed`, `failed`, `errors`, `duration_ms`, `coverage`, `likely_flake`.
- `excluded_sensitive`: danh sách file nhạy cảm đã bị bỏ qua khi quét.
