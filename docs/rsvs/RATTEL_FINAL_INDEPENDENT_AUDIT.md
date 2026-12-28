> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# RATTEL v0.2 — FINAL INDEPENDENT ADVERSARIAL AUDIT

- **Giai đoạn:** **Giai đoạn A — Baseline Audit** *(chưa có `FINAL_VERIFICATION_REPORT.md` và checkpoint mới từ Codex cho Giai đoạn B)*.
- **Vai trò:** Independent Principal Auditor (read-only trên production source; không commit/merge/reset/push).
- **Release Gate Recommendation:** **`REJECTED`** *(còn P0 đã tái hiện trên snapshot `JAIKA-AUDIT-20261229-0036` và 2 lỗ hổng SMT mới về proof integrity / soundness)*.

---

## 1. Snapshot Provenance

- **Checkpoint ID:** `JAIKA-AUDIT-20261229-0036`
- **Audit Snapshot Path (tách biệt, tạo qua `git archive`):** `[local path]`
- **Source Fingerprint (khớp 100%):** `7c3207109b7e951c93698b8b6c6aabb833f80bf72edfe5cfc6b61212690a289d`
- **Adversarial Archive SHA-256 (khớp 100%):** `9ae412fb8b8ee5531c3ad7a476df4f289596bf91a090c240886be5280d5615cd`
- **Commits kiểm toán:**
  - `rattel_be`: `2b2d2d1`
  - `rattel_fe`: `686a249`
  - `haness_be`: `68080d8`
  - `haness_fe`: `074fcfb`
  - `adversarial-corpus`: `bdfb188`
- **Môi trường:** `Windows-11-10.0.26300-SP0`, Python `3.14.3`, `z3 5.5.0`, `hypothesis 6.179.0`, `psutil` **NOT installed**, `pytest` **NOT installed**.
- **Trạng thái `FINAL_VERIFICATION_REPORT.md`:** Không tồn tại → chưa thể thực hiện Giai đoạn B.

---

## 2. ADV-01 → ADV-08 Delta

| Finding | Release Status | Evidence thực tế trên Audit Snapshot |
|---|---|---|
| **ADV-01** | `PARTIALLY_VERIFIED` (**P0 open**) | 6/6 bypass không còn trả `PROVEN_ABSENT` (trả `NO_PATTERN_DETECTED`). `requires=lambda x: True` được chấp nhận (`passed=true`). `trivial_tautology_contract` trả `passed=false, violations=1`. **Còn lỗi (P0):** `invalid_non_callable_requires.py` trả `passed=true, violations=0` (`contracts.py:423-490` không kiểm tra tính callable của AST node `requires`/`ensures`). |
| **ADV-02** | `FAILED` (**P0 open**) | Chạy với `RATTEL_TRUSTED_PROJECT` trỏ đúng vào fixture `adv02_modulenotfound`: `exit=1`, `ERROR: test_app`, nhưng bị regex `No module named` tại `project_runner.py:265` gộp thành **`kind="skip"`**, dẫn đến `quality_gate="INCOMPLETE"`, `test_status="INCOMPLETE"` thay vì `FAIL`. |
| **ADV-03** | `FAILED` (**P0 open**) | `_run_plan` (`project_runner.py:306-313`) bắt `subprocess.TimeoutExpired` và trả cứng **`kind="skip"`** (`"Timed out after 1s."`). Ở tầng `governor.run`, `TASK_TIMEOUT` có ném `BudgetExceeded("TASK_TIMEOUT")` và dọn được process tree (xem Mục 4). |
| **ADV-04** | `FAILED` (**P0 open**) | `_audit_hook` (`contracts.py:63`) thiếu `"os.mkdir"` (cũng thiếu `os.symlink`, `os.link`, `os.chmod`, `os.utime`). Fixture `os.mkdir(target)` dưới `@contract(forbids=("filesystem_write",))` trả `blocked=false, dir_created=true, result="NO EXCEPTION"`. |
| **ADV-05** | `MITIGATED` | `fuzz_project` từ chối mặc định (`PermissionError: Project execution requires an exact absolute RATTEL_TRUSTED_PROJECT set by the operator.`), `dir_created_during_fuzz=false`, `passed=false`. **Lưu ý:** đây là fail-closed trust gate, không phải OS sandbox hoàn chỉnh. |
| **ADV-06** | `PARTIALLY_VERIFIED` (**P1 open**) | Test AST sinh tự động từ `haness_be` vẫn trả `unittest_rc=0` (`Ran 4 tests in 0.003s — OK`) trên `calc.py` lỗi cố ý (`add` trả `-999999`). Chưa có oracle độc lập cho chức năng. |
| **ADV-07** | `PARTIALLY_VERIFIED` | `/api/contract-verify` trả `passed=false`, `spec_hash_matched=true`, `has_source_hashes_in_report=true`, và thay đổi file source làm đổi ngay `source_fingerprint` (`09cbc7029d4e804e` → `5238af8d4779e79d`). Tuy nhiên `spec.ensures` mới dừng ở gate `SPEC_OBLIGATIONS_NOT_EVALUATED`, chưa đánh giá biểu thức thật. |
| **ADV-08** | `VERIFIED` | Kể cả khi đặt `RATTEL_TRUSTED_PROJECT`, repo không có manifest (`index.ts`) vẫn trả `passed=false, quality_gate="INCOMPLETE", test_status="INCOMPLETE"` (không còn silent pass). |

---

## 3. SMT Adversarial Results (Independent Z3 Probes)

Nguồn bằng chứng thô: `[local path]`.

| Probe | Kết quả | Đánh giá |
|---|---|---|
| `tuple_tautology_bypass` (`return (x, x+1)`, `ensures: result[0] == result[0]`) | **`PROVEN_ALL_X` (`unsat`)** | **FAIL (F-NEW-01)** — vacuous/tautological proof lọt qua gate |
| `tuple_weak_ensures` (`return (x, -999)`, `ensures: result[0] >= 0 or result[0] < 0`) | **`PROVEN_ALL_X` (`unsat`)** | **FAIL (F-NEW-01)** — lọt qua gate |
| `async_shadow_builtin` (`async def min(...)` + `clamp` gọi `min(x, 10)`) | **`PROVEN_ALL_X` (`unsat`)** | **FAIL (F-NEW-02)** — false PROVEN (runtime trả coroutine!) |
| `neg_floordiv_true` (`x // y` Euclidean floor semantics) | `PROVEN_ALL_X` (`unsat`) | `VERIFIED` |
| `neg_mod_ident` (`(x // y) * y + (x % y) == x`, timeout 250ms) | `UNVERIFIED` (`unknown`) | `VERIFIED` (timeout không bị gộp thành PASS) |
| `unsat_precondition` (`x > 5 and x < 3`) | `UNSUPPORTED` (`unsat`) | `VERIFIED` (không vacuous proof) |
| `scalar_tautology` (`result == result`) | `UNSUPPORTED` (`unsat`) | `VERIFIED` |
| `short_circuit_div` (`x != 0 and 10 // x > 0`) | `PROVEN_ALL_X` (`unsat`) | `VERIFIED` |
| `float_reject` | `UNSUPPORTED` (`float_semantics`) | `VERIFIED` |
| `nonlinear_timeout` (cubic Diophantine, 250ms) | `UNVERIFIED` (`unknown`) | `VERIFIED` |

---

## 4. Windows Verification Results

| Hạng mục | Trạng thái | Bằng chứng thực tế |
|---|---|---|
| `governor.run` timeout & child process tree cleanup | `VERIFIED` | Script cha spawn `python` con ngủ 30s (`PID 51836`). `Budget(task_seconds=1.2)` ném `BudgetExceeded("TASK_TIMEOUT")` sau `1.692s`; kiểm tra `Get-Process -Id 51836` xác nhận `PID_51836_ALIVE=False`. |
| `psutil` RAM monitoring / hard limit | `FAILED` (**F-NEW-03**) | `ModuleNotFoundError: No module named 'psutil'` → `governor.py` trả `peak_sampled_rss_bytes: null`, `ram_measurement: "unavailable"`. Không có enforced kernel memory limit và không có sampled RSS trên host hiện tại. |
| `Jaika.exe` binary presence | `PARTIALLY_VERIFIED` | Tồn tại `[local path]` (`3,684,838` bytes, build `2026-12-28T12:24:10+07:00`). |
| `Jaika.exe` startup, UI, SSE, Dashboard, Desktop flow | `NOT_VERIFIED` | Chưa chạy kiểm thử tương tác GUI / E2E trên bản đóng gói khớp checkpoint `2b2d2d1` (và thư mục `desktop/` nằm ngoài Git). |
| `rattel_verify.cli` | `PARTIALLY_VERIFIED` | Import module thành công; chưa chạy E2E CLI workflow đầy đủ trong vòng A. |

---

## 5. Resource Measurements

- **Ngân sách mục tiêu:** 2–3 GB RAM.
- **Cách đo:** `psutil` process tree sampling mỗi `40ms` trong `governor.py`.
- **Thực tế đo được ở vòng A:** `peak_sampled_rss_bytes: null`, `ram_measurement: "unavailable"` do thiếu `psutil` trên Python 3.14.3.
- **Phân biệt rõ:** `configured limit` (mặc định `2048 MB` trong profile `STANDARD`) **≠** `enforced limit` (hiện **không có** Job Object / cgroup hard limit).

---

## 6. New Findings

### `F-NEW-01` — Tuple Return Bypasses Tautological Postcondition Gate
- **Severity:** `P1` (Proof Integrity / Vacuous Proof)
- **Source:** `rattel_be/rattel_verify/smt_prover.py:440`
- **Root cause:** Điều kiện `if not isinstance(result_expr, tuple):` bỏ qua toàn bộ kiểm tra `tautological_postcondition` và `contradictory_postconditions` khi hàm trả về `tuple`.
- **Reproduction:** Gọi `prove_source_smt` trên `def pair(x: int) -> tuple: return (x, x + 1)` với `@contract(ensures=lambda result: result[0] == result[0])`.
- **Actual behavior:** `status="PROVEN_ALL_X"`, `solver_result="unsat"`.
- **Expected behavior:** `status="UNSUPPORTED"`, `detail="tautological_postcondition"`.
- **Evidence:** `independent_audit_probes.json` → `SMT_PROBES.tuple_tautology_bypass`, `tuple_weak_ensures`.
- **Blast radius:** Mọi hàm trả về `tuple` có thể nhận chứng nhận `PROVEN_ALL_X` cho postcondition vô nghĩa.
- **Recommended fix:** Tạo tuple fresh vars `[z3.FreshConst(e.sort(), prefix=f"rattel_out_{i}") for i, e in enumerate(result_expr)]` thay vì bỏ qua khi `isinstance(result_expr, tuple)`.
- **Regression test:** Thêm test khẳng định `pair` với `result[0] == result[0]` và `bad_pair` với `result[0] >= 0 or result[0] < 0` trả `UNSUPPORTED`.

### `F-NEW-02` — `async def` Shadowed Builtin Bypasses Soundness Check
- **Severity:** `P1` (SMT Soundness / False `PROVEN_ALL_X`)
- **Source:** `rattel_be/rattel_verify/smt_prover.py:568`
- **Root cause:** `shadowed.update(n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef)))` bỏ sót `ast.AsyncFunctionDef`.
- **Reproduction:** Khai báo `async def min(a, b): return 999999` cùng module với `@contract(requires=lambda x: x > 0, ensures=lambda x, result: result <= x) def clamp(x: int) -> int: return min(x, 10)`.
- **Actual behavior:** `status="PROVEN_ALL_X"`, `solver_result="unsat"` dù lúc chạy `min(x, 10)` trả về coroutine object.
- **Expected behavior:** `status="UNSUPPORTED"`, `detail="shadowed builtin"`.
- **Evidence:** `independent_audit_probes.json` → `SMT_PROBES.async_shadow_builtin`.
- **Blast radius:** Module định nghĩa `async def min/max/abs` có thể bị chứng minh sai `PROVEN_ALL_X`.
- **Recommended fix:** Mở rộng tuple thành `(ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)`.
- **Regression test:** Thêm test cho `async def min`, `async def max`, `async def abs`.

### `F-NEW-03` — Missing `psutil` Silently Disables RAM Budget Monitoring & Enforcement
- **Severity:** `P1` (Windows Resource Safety)
- **Source:** `rattel_be/rattel_verify/governor.py:11-13, 39-41, 61-75`
- **Root cause:** `try: import psutil except ImportError: psutil = None` khiến môi trường thiếu `psutil` không đo được RSS và không kích hoạt `MEMORY_BUDGET`.
- **Reproduction:** Chạy `governor.run` trên Python 3.14.3 hiện tại và xem `budget.stats()`.
- **Actual behavior:** `peak_sampled_rss_bytes: null`, `ram_measurement: "unavailable"`.
- **Expected behavior:** Khai báo `psutil` là dependency bắt buộc trong `pyproject.toml`, cảnh báo rõ (hoặc fail-closed/downgrade gate) khi không đo được RAM trên profile giới hạn RAM.
- **Evidence:** `independent_audit_probes.json` → `ADV-03_governor_cleanup.stats`; `py -c "import psutil"` → `ModuleNotFoundError`.
- **Blast radius:** Ngân sách 2–3 GB RAM không được giám sát/thực thi trên Windows khi thiếu `psutil`.
- **Recommended fix:** Cài/khai báo `psutil` và thêm warning/gate rõ ràng khi `psutil is None`.
- **Regression test:** Test xác nhận `ram_measurement != "unavailable"` hoặc có warning rõ khi giả lập `psutil=None`.

---

## 7. Unresolved Findings

- **P0:** `ADV-01` (non-callable `requires`/`ensures`), `ADV-02` (`ModuleNotFoundError` masked as `skip`), `ADV-03` (`TimeoutExpired` masked as `skip` trong `_run_plan`), `ADV-04` (`os.mkdir` missing trong `_audit_hook`).
- **P1:** `ADV-06` (weak AST smoke test), `ADV-07` (chưa đánh giá biểu thức `spec.ensures`), `F-NEW-01`, `F-NEW-02`, `F-NEW-03`.
- **Unverified Windows E2E:** `Jaika.exe`, Dashboard UI, SSE, Desktop history/counterexample display trên đúng checkpoint mới.

---

## 8. Release Recommendation & Việc Codex cần sửa tiếp

**Quyết định đề xuất:** **`REJECTED`** (chưa sẵn sàng phát hành; chờ Codex xử lý và bàn giao checkpoint mới kèm `FINAL_VERIFICATION_REPORT.md` cho Giai đoạn B).

**Danh sách ngắn việc Codex cần sửa trước Giai đoạn B:**
1. **`ADV-01` (`contracts.py:423-490`):** Reject non-callable `requires`/`ensures` ở tầng AST (`INVALID_PREDICATE`, `passed=false`).
2. **`ADV-02` (`project_runner.py:265`):** Không dùng regex `No module named` trên stderr của test runner để biến lỗi import ứng dụng thành `skip`; chỉ skip khi thiếu tool thực thi test (`FileNotFoundError` / `No module named pytest|unittest`).
3. **`ADV-03` (`project_runner.py:306-313`):** Đổi `subprocess.TimeoutExpired` từ `kind="skip"` sang `kind="fail"` (hoặc `timeout` được `evidence.gate` và `test_status` xử lý là `FAIL` / `TIMEOUT`).
4. **`ADV-04` (`contracts.py:63`):** Bổ sung `"os.mkdir"`, `"os.symlink"`, `"os.link"`, `"os.chmod"`, `"os.utime"` vào `_audit_hook` và ghi rõ giới hạn đây là runtime monitoring, không phải OS sandbox.
5. **`F-NEW-01` (`smt_prover.py:440`):** Áp dụng kiểm tra tautology/contradiction cho cả giá trị trả về dạng `tuple`.
6. **`F-NEW-02` (`smt_prover.py:568`):** Thêm `ast.AsyncFunctionDef` vào tập kiểm tra `shadowed`.
7. **`F-NEW-03` (`governor.py` / `pyproject.toml`):** Khai báo/cài `psutil` trên Windows (hoặc báo cảnh báo rõ khi `psutil=None`).
8. **Bàn giao Giai đoạn B:** Xuất checkpoint mới + `FINAL_VERIFICATION_REPORT.md` (và rebuild `Jaika.exe` / kiểm tra GUI nếu cập nhật Desktop).
