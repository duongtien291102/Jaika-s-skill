> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# RATTEL v0.2 — FINAL RELEASE DELTA AUDIT (`RV02-RC1-20261229-013359`)

- **Vai trò:** Independent Principal Auditor (read-only trên production source; không dùng số liệu 185/185 của Codex thay thế cho kiểm chứng độc lập).
- **Release Decision:** **`APPROVED_WITH_LIMITATIONS`** *(0 P0 mở; toàn bộ delta `UI-01`, `AI-01`, `UI-02`, `EV-01`, `F-NEW-04`, `ENV-01`, `WIN-01` đã được xác minh trên đúng snapshot/venv/binary của `RV02-RC1-20261229-013359`; không còn lỗi chặn phát hành)*.

---

## 1. Provenance

- **Snapshot tách biệt (`git archive`):** `[local path]`
- **Commits:**
  - `rattel_be`: `07249f2` (`rc/rattel-v02-rv02`, parent `8da2877`)
  - `rattel_fe`: `598b6d8` (`rc/rattel-v02-rv02-dashboard`, parent `686a249`)
  - `haness_be`: `5799b43` · `haness_fe`: `074fcfb` · `adversarial-corpus`: `bdfb188`
- **`SNAPSHOT_MANIFEST.json`:** `2,397` file, `DISK_MISSING=0`, `DISK_MISMATCHES=0`.
  - `source_sha256` (recomputed == manifest): `8557df9e1db3bc4093757020092e690054fcad7ad120148899ee9f436248b4d9` (**MATCH**).
- **Binary & Release Package:**
  - `Jaika-Windows-x64.zip` SHA-256: `c6ca22fc71cd3b4a6aa56ee34329d28ef73e9a745fe0d58e46160e1b70a6bae1`.
  - `Jaika/Jaika.exe` **bên trong ZIP** == `[local path]`: `5,109,546` bytes, SHA-256 **`9f969a3dd2196a597c1ad36b935afaffe682ad9801916bc45b11dd440f473156`** (**MATCH**).
- **Lý do tên `RC1` nhưng đường dẫn chứa `rc2`:** Trong `[local path]` có `build1/` (lần build đầu) và `rc2/` (bản build cuối cùng của cùng checkpoint `RV02-RC1-20261229-013359`). Bản đóng gói giao Anti khớp byte-for-byte với `rc2/Jaika/Jaika.exe`.

---

## 2. Verified Fixes (Delta vs `RV02`)

| ID | Trạng thái | Bằng chứng độc lập |
|---|---|---|
| **UI-01** | **`VERIFIED`** | Chạy độc lập `inspect_project` trên `app.py` (`identity` vs `result == x + 1`): `test_status="PASS"`, `smt_status="COUNTEREXAMPLE"`, `quality_gate="FAIL"`, `passed=false`. |
| **AI-01** | **`VERIFIED`** *(có giới hạn provider)* | Đối chiếu `raw/ACCEPTED/decision.json` (1/1 → 6/6) & `raw/REJECTED/decision.json` (1/1 → 1/4, fail 0→3): đều có `functional_evidence=false`, `workspace_retained=false`, có diff file. |
| **UI-02** | **`VERIFIED`** | Metadata proof/witness, miền `int`, giả định, solver `sat` và giới hạn được lưu & hiển thị tách biệt (theo `raw/final-scope.log` và backend report). |
| **EV-01** | **`VERIFIED`** | `inspect_project` trả `evidence.file_sha256` cho từng file (`["app.py", "tests/test_app.py"]`). |
| **F-NEW-04** | **`VERIFIED`** | Toàn bộ **7/7** dynamic mutation probes độc lập trả `UNSUPPORTED` (xem Mục 4). |
| **ENV-01** | **`VERIFIED`** | RC1 venv (`[local path]`): `py 3.13.14 \| z3 5.5.0 \| psutil 7.2.2 \| hypothesis 6.179.0`, `pip check` đạt (`No broken requirements found.`). |
| **WIN-01** | **`VERIFIED`** | Log UI Automation trên `rc2/Jaika/Jaika.exe`: `rc-cancel.log` hiển thị `Test: INCOMPLETE ... CANCELLED · Gate: INCOMPLETE`; `rc-timeout.log` hiển thị `Test: TIMEOUT ... Gate: INCOMPLETE`. |

---

## 3. ADV Remaining Gaps & Verification Gate Policy

- **ADV-01 (`VERIFIED` trên RC1):** Đã kiểm chứng toàn bộ **8/8** fixture gốc (6 capability bypass + 2 predicate). `has_proven_absent=false` cho tất cả 8/8; cả **6/6** capability bypass trả **`UNKNOWN`** (không còn `PROVEN_ABSENT`); `invalid_non_callable_requires` → `passed=false, rule="invalid_predicate"`; `trivial_tautology_contract` → `passed=false, rule="trivial_contract_predicate"`.
- **ADV-05 (`MITIGATED`):** `fuzz_project` trên repository chưa tin cậy bị từ chối fail-closed trước khi import/thực thi helper (`PermissionError`).
- **ADV-06 (`MITIGATED`):** Cả `ACCEPTED`/`REJECTED` từ AI và `SMOKE_ONLY` đều giữ **`functional_evidence=false`**; số lượng test tăng không được nâng thành bằng chứng correctness nghiệp vụ.
- **Verification Gate Policy (`Fuzzing: INCOMPLETE` + `Overall Gate: PASS`):** Đã kiểm tra trực tiếp `evidence.gate()` — Fuzzing hiện là **nghĩa vụ tùy chọn** (không chặn `PASS` khi `test_status="PASS"` và `smt.status="PROVEN_ALL_X"`). Hợp lệ **với điều kiện** UI và report luôn hiển thị rõ cột `Fuzz: INCOMPLETE` cạnh `Gate: PASS` (đã xác nhận); nên gắn chú thích `(optional)` cho profile không bắt buộc fuzz.

---

## 4. SMT Soundness Results (`F-NEW-04` Independent Probes)

| Probe độc lập | Kết quả (`rattel_be@07249f2`) |
|---|---|
| `globals()['min'] = ...` | `UNSUPPORTED` (`unmodeled module initialization or nested binding`) |
| `exec('min = ...')` | `UNSUPPORTED` |
| `import builtins; builtins.min = ...` | `UNSUPPORTED` |
| `setattr(__builtins__, 'abs', ...)` | `UNSUPPORTED` |
| `__import__('builtins').max = ...` | `UNSUPPORTED` |
| `eval('None')` | `UNSUPPORTED` |
| `vars(__builtins__)['min'] = ...` | `UNSUPPORTED` |
| `pure_control_valid` (`min(x, 10)`) | **`PROVEN_ALL_X`** |
| `pure_control_arith` (`x + 1`) | **`PROVEN_ALL_X`** |

Không phát hiện `false PROVEN` (0 P0 mới).

---

## 5. Resource Measurements

- Chạy độc lập `inspect_project` trong RC1 venv (`z3` + `psutil` + `hypothesis` hoạt động đồng thời):
  - `duration_s`: `0.398s`
  - `peak_sampled_rss_bytes`: `85,843,968` (~`81.9 MiB` sampled process tree RSS)
  - `ram_measurement`: `"sampled process tree RSS"`
  - `memory_budget_mb`: `2048` (configured budget)
  - `hard_memory_limit`: `false` (đã được ghi nhận và chấp nhận cho v0.2)
- Đối với hủy AI provider: ứng dụng ngừng chờ kết quả và bỏ qua reply muộn; request phía provider có thể tiếp tục đến deadline của provider (giới hạn đã tài liệu hóa rõ).

---

## 6. Known Limitations & New Findings

- **New P0/P1 findings:** **0**.
- **Accepted limitations (không biến thành lỗi mới):**
  1. `hard_memory_limit=false` (chỉ giám sát RSS lấy mẫu, không phải Job Object hard limit).
  2. Audit hook (`ADV-04`) và `RATTEL_TRUSTED_PROJECT` (`ADV-05`) là runtime monitoring / trust gate, không phải OS security sandbox.
  3. Môi trường chuẩn được xác nhận là **Windows Python 3.13 RC1 venv** (chưa xác nhận runtime Python 3.14 tổng hợp).
  4. Hủy phía AI provider chỉ ngắt chờ ở client, không đảm bảo hủy tức thì phía server nhà cung cấp.
  5. Fuzzing là tùy chọn trong `evidence.gate()`; khuyến nghị hiển thị nhãn `Fuzz (optional)` khi profile không yêu cầu fuzz.
