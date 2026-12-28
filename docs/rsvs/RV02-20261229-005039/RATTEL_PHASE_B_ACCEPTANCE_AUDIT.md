> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# RATTEL v0.2 — PHASE B FINAL ACCEPTANCE AUDIT

- **Checkpoint kiểm toán:** `RV02-20261229-005039`
- **Vai trò:** Independent Principal Auditor (read-only trên production source; không dùng số liệu 180/180 của Codex làm bằng chứng thay thế).
- **Release Gate Verdict:** **`APPROVED_WITH_LIMITATIONS`** *(0 P0 mở; toàn bộ `ADV-01..08` và `F-NEW-01..03` đã được xác minh độc lập trên snapshot cố định; các giới hạn đã biết đều fail-closed và được ghi nhận minh bạch).*

---

## 1. Snapshot Provenance & Archive Verification

- **Snapshot tách biệt (`git archive`):** `[local path]`
- **Commits:** `rattel_be@8da287708c4d4af9f9846ce9c79d9c910cd9ffce` · `haness_be@5799b436ee0965bb110bae15e4cfc4d04d70aef1` · `adversarial-corpus@bdfb188`
- **`SNAPSHOT_MANIFEST.json`:** `2,393` file, `DISK_MISSING=0`, `DISK_MISMATCHES=0`.
  - `source_sha256` (recomputed == manifest): `a2c36ad657d70f54575a57627b2dbac2ac18dce4e43b8f970d18cd52a2dfb888` (**MATCH**).
- **Original archive (`rattel-adversarial-corpus.zip`):** `9ae412fb8b8ee5531c3ad7a476df4f289596bf91a090c240886be5280d5615cd` (**MATCH**).
- **Inner script (`audit_adversarial.py`):** `0c05ac8cf7298d5ed4ff52e9bba242dd4e5d984827f51233e09b77fa2df233d9` (**MATCH**).
- **Executable:** `[local path]` (`3,879,059` bytes, SHA-256 `3d732c4d1349f786a1fe5e32625eb784ec7909a419590b6961ac53f4340d335a`, **MATCH** manifest).

---

## 2. Delta Kiểm tra độc lập `ADV-01..08` & `F-NEW-01..03`

| Hạng mục | Phase A (`2b2d2d1`) | Phase B (`8da2877` / `5799b43`) | Bằng chứng độc lập |
|---|---|---|---|
| **ADV-01** | `PARTIALLY_VERIFIED` (P0) | **`VERIFIED`** | 6/6 bypass → `UNKNOWN`; `invalid_non_callable_requires` → `passed=false, violations=1, rule="invalid_predicate"`; `trivial_tautology_contract` → `passed=false, violations=1`; `requires=lambda x: True` → `passed=true`. |
| **ADV-02** | `FAILED` (P0) | **`VERIFIED`** | Chạy có `RATTEL_TRUSTED_PROJECT`: `passed=false, quality_gate="FAIL", test_status="FAIL", kind="fail", reason="DEPENDENCY_MISSING"`. |
| **ADV-03** | `FAILED` (P0) | **`VERIFIED`** | `_run_plan` → `kind="timeout"`. `governor.run` → `TASK_TIMEOUT` sau `1.957s`, `child_pid=7060`, `child_alive_after_kill=false`. Cancellation → `CANCELLED` sau `0.891s`. |
| **ADV-04** | `FAILED` (P0) | **`VERIFIED`** | `os.mkdir` & `os.makedirs` đều `blocked=true, dir_created=false` (audit hook runtime monitoring, không phải OS sandbox). |
| **ADV-05** | `MITIGATED` | **`MITIGATED`** | Untrusted `fuzz_project` fail-closed (`PermissionError`). Chưa phải OS sandbox hoàn chỉnh. |
| **ADV-06** | `PARTIALLY_VERIFIED` (P1) | **`MITIGATED`** | `haness_be` gắn `test_quality="SMOKE_ONLY"`, `functional_evidence=false`. Smoke template vẫn có `except (ValueError, TypeError): pass` nên chỉ được coi là smoke, không tính coverage chức năng. |
| **ADV-07** | `PARTIALLY_VERIFIED` | **`VERIFIED`** | Với Z3 (Py 3.14): `false_ensures` (`result == 999999`) → `passed=false, quality_gate="FAIL", status="VIOLATED", symbolic_witness={"a":"1000000","b":"0","result":"1000000"}`; `true_ensures` (`result == a + b`) → `passed=true, quality_gate="PASS", status="PROVEN"`; `taut_ensures` (`result == result`) → `passed=false, quality_gate="INCOMPLETE", unsupported=1`; thiếu Z3 (Py 3.13) → `passed=false, quality_gate="INCOMPLETE", detail="Missing z3-solver"`. `inspect_report.evidence.source_fingerprint` luôn có. |
| **ADV-08** | `VERIFIED` | **`VERIFIED`** | Kể cả khi trusted, repo không manifest trả `passed=false, quality_gate="INCOMPLETE", test_status="INCOMPLETE"`. |
| **F-NEW-01** | `FAILED` (P1) | **`VERIFIED`** | Scalar, tuple và nested tuple tautology (`result[0] == result[0]`, `result[0] >= 0 or result[0] < 0`, `result[0][0] == result[0][0]`) đều trả `UNSUPPORTED | tautological_postcondition`. |
| **F-NEW-02** | `FAILED` (P1) | **`VERIFIED`** | `async def min`, `except Exception as abs`, `del min`, comprehension shadow đều trả `UNSUPPORTED | shadowed builtin`. |
| **F-NEW-03** | `FAILED` (P1) | **`VERIFIED`** | Py 3.13 có `psutil 7.2.2` đo được `peak_sampled_rss_bytes` (`49.3 MB` / `63.3 MB`). Khi giả lập `psutil=None` trả `RESOURCE_MONITOR_UNAVAILABLE`, `hard_memory_limit=false`. |

---

## 3. Săn False `PROVEN` trong SMT Translator

| Probe | Kết quả | Đánh giá |
|---|---|---|
| `tuple_valid_useful` | `PROVEN_ALL_X` | `VERIFIED` |
| `valid_simple_int` | `PROVEN_ALL_X` | `VERIFIED` |
| `short_circuit_or_div` | `PROVEN_ALL_X` | `VERIFIED` |
| `non_bool_if_int` | `UNSUPPORTED` (`if condition must be bool`) | `VERIFIED` |
| `unary_minus_bool` | `UNSUPPORTED` | `VERIFIED` |
| `div_in_ensures` | `UNSUPPORTED` (`adequacy requires total output predicates`) | `VERIFIED` |
| `bool_as_int_add` (`x + True`) | `PROVEN_ALL_X` | `VERIFIED` (trong Python `x + True == x + 1 > x`) |
| `shadow_globals_dict` (`globals()['min'] = ...`) | `PROVEN_ALL_X` | **Giới hạn đã tài liệu hóa (`F-NEW-04`, P2)** |
| `exec_shadow_min` (`exec('min = ...')`) | `PROVEN_ALL_X` | **Giới hạn đã tài liệu hóa (`F-NEW-04`, P2)** |
| `builtins_setattr_shadow` (`builtins.min = ...`) | `PROVEN_ALL_X` | **Giới hạn đã tài liệu hóa (`F-NEW-04`, P2)** |

---

## 4. Windows Verification & Resource Assessment

- **Process tree cleanup (`governor.run`):** `VERIFIED` (`child_pid=7060`, `child_alive_after_kill=false`).
- **Cancellation (`governor.Budget(cancel=...)`):** `VERIFIED` (`CANCELLED` sau `0.891s`).
- **RAM monitoring:** `VERIFIED` trên Python 3.13 (`psutil 7.2.2`, `sampled process tree RSS`, `hard_memory_limit=false`).
- **GUI `Jaika.exe` E2E (Desktop/Dashboard/History/Counterexample UI):** `NOT_VERIFIED` trong lượt tự động này (đã xác nhận hash binary khớp manifest; chưa chạy kiểm thử tương tác chuột/UI).

---

## 5. Giới hạn còn lại & Việc nên làm tiếp (non-blocking P1/P2)

1. **Tách môi trường Python trên máy Windows:** `Python 3.13.14` có `psutil 7.2.2` nhưng thiếu `z3-solver`; `Python 3.14.3` có `z3 5.5.0` nhưng thiếu `psutil`. Nên cài đủ cả `z3-solver` + `psutil` vào **một** môi trường chạy chuẩn (để không vừa chạy vừa thiếu Z3 hoặc thiếu RSS monitor).
2. **`F-NEW-04` (P2 — dynamic mutation):** `globals()[...]`, `exec(...)`, `builtins.min = ...` nằm ngoài mô hình tĩnh AST; nếu muốn chặt hơn có thể trả `UNSUPPORTED` khi phát hiện `globals()`/`exec()`/`setattr(builtins, ...)` trong cùng module.
3. **Không có kernel hard memory limit:** `hard_memory_limit=false` (chỉ sampled RSS).
4. **Không phải OS sandbox (`ADV-04`/`ADV-05`):** Audit hook và `RATTEL_TRUSTED_PROJECT` chỉ là runtime monitoring + trust gate.
5. **UI E2E thủ công trước khi phát hành rộng:** Kiểm tra nhanh luồng Dashboard / Desktop / History / Counterexample trên `[local path]`.
