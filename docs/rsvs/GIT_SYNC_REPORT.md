> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# JAIKA — GIT_SYNC_REPORT

- **Trạng thái cuối cùng:** `PARTIALLY_SYNCHRONIZED` *(toàn bộ 7/7 Git repository đã đồng bộ 100% với GitHub; các thư mục cấp gốc nằm ngoài Git như `desktop/`, `docs/rsvs/`, `examples/`, `skills/`, `tools/` được bảo toàn trong backup local và chưa tạo repo/nhánh mới theo nguyên tắc an toàn).*
- **Audit Checkpoint ID:** `JAIKA-AUDIT-20261229-0036`
- **Backup Checkpoint:** `[local path]` (77 file, `VERIFY_MISMATCHES=0`)
- **Source Fingerprint (SHA-256 trên 7 repo HEAD):** `7c3207109b7e951c93698b8b6c6aabb833f80bf72edfe5cfc6b61212690a289d`
- **Test Result Fingerprint (`docs/rsvs/adv_round_results_20261229.json`):** `cd2b3241fd170c771959459464171b0249146f7d94e0e90f22b105707483aa97`
- **Remote:** `http[local path]`

## 1. Bảng trạng thái đồng bộ repository

| Repository | Branch | Previous HEAD | Current LOCAL HEAD | REMOTE HEAD | Ahead | Behind | Status |
|---|---|---|---|---|---:|---:|---|
| `rattel_be` | `rattel_be` | `584d51f` | `2b2d2d1` | `2b2d2d1` | 0 | 0 | SYNCHRONIZED |
| `rattel_fe` | `rattel_fe` | `f1ee150` | `686a249` | `686a249` | 0 | 0 | SYNCHRONIZED |
| `haness_be` | `haness_be` | `a297939` | `68080d8` | `68080d8` | 0 | 0 | SYNCHRONIZED |
| `haness_fe` | `haness_fe` | `e348eda` | `074fcfb` | `074fcfb` | 0 | 0 | SYNCHRONIZED |
| `negative-space-thingking` | `negative-space-thingking` | `bd9ae56` | `bd9ae56` | `bd9ae56` | 0 | 0 | UP_TO_DATE |
| `phonebox` | `phonebox` | `5828d75` | `5828d75` | `5828d75` | 0 | 0 | UP_TO_DATE |
| `adversarial-corpus` | `adversarial-corpus` | *(new clone)* | `bdfb188` | `bdfb188` | 0 | 0 | UP_TO_DATE |

**Full commit hashes tại checkpoint:**
- `rattel_be`: `2b2d2d133cdebb9cc665ab5dfb3fd3c24a359356`
- `rattel_fe`: `686a249d40b4a1cb616cb4739ee27aedc7c34452`
- `haness_be`: `68080d8f890f3ba80b9d01dd6178036129d56373`
- `haness_fe`: `074fcfbe5a62453560e348a3056ea8d15d44f1cb`
- `negative-space-thingking`: `bd9ae56c561d784d6bd7e3c05ce71b983a3ad244`
- `phonebox`: `5828d7547f56173bee78ae0fdafee030f1feef5a`
- `adversarial-corpus`: `bdfb188dabd31cab4b814aa8377470682d4d714a`

## 2. Danh sách commit mới đã push

| Repository | Commit | Message | Thay đổi |
|---|---|---|---|
| `rattel_be` | `2b2d2d1` | `feat(rattel_be): sync Z3 SMT prover, evidence/trust gates, fuzzers, witness, and regression tests` | 33 files changed, +4530 / -66 |
| `rattel_fe` | `686a249` | `feat(rattel_fe): sync quality_gate display updates and UI refinements` | 3 files changed, +417 / -84 |
| `haness_be` | `68080d8` | `feat(haness_be): sync spec evaluation gates, multi-lang test generation, and regression tests` | 12 files changed, +1351 / -24 |
| `haness_fe` | `074fcfb` | `feat(haness_fe): sync spec/verification UI updates` | 2 files changed, +86 / -1 |

## 3. File mới được bảo toàn

- **`rattel_be` (21 file mới):** `.github/workflows/verify.yml`, `rattel_verify/evidence.py`, `rattel_verify/governor.py`, `rattel_verify/js_fuzzer.py`, `rattel_verify/pbt_runner.py`, `rattel_verify/smt_prover.py`, `rattel_verify/stack_detector.py`, `rattel_verify/test_runner_adapter.py`, `rattel_verify/trust.py`, `rattel_verify/witness.py`, `scripts/hot_conformance.py`, `tests/test_internal_audit_regression.py`, `tests/test_internal_spec_gate.py`, `tests/test_js_fuzzer.py`, `tests/test_pbt_runner.py`, `tests/test_proof_integrity.py`, `tests/test_runner_adapter.py`, `tests/test_smt_prover.py`, `tests/test_smt_semantics.py`, `tests/test_stack_detector.py`, `tests/test_verification_evidence.py`.
- **`haness_be` (4 file mới):** `tests/test_extract_signatures.py`, `tests/test_gen_dotnet.py`, `tests/test_gen_go.py`, `tests/test_gen_js.py`.
- **`adversarial-corpus`:** Clone nguyên bản từ `origin/adversarial-corpus` (`bdfb188`). Xác minh `rattel-adversarial-corpus.zip` SHA-256 = `9ae412fb8b8ee5531c3ad7a476df4f289596bf91a090c240886be5280d5615cd` (**khớp 100%**).

## 4. Thành phần chưa thể đồng bộ lên GitHub (ngoài Git local)

Workspace `[local path]` không có root `.git`. Các thành phần sau không thuộc 7 repo trên, nên **đã backup đầy đủ** tại `[local path]` nhưng **chưa push lên GitHub** (không tự tạo repo/branch mới):

- `desktop/` (`build.ps1`, `haness_history.py`, `haness_pipeline.py`, `jaika.py`, `project_workflow.py`, `jaika.ico`, `jaika.png`)
- `docs/` (`USER_GUIDE.md`, `docs/rsvs/*` gồm `ADV_REGRESSION_REPORT.md`, `IMPLEMENTATION_DELTA.md`, `round_results.json`, `adv_round_results_20261229.json`, `GIT_SYNC_REPORT.md`)
- `examples/` (`discount`, `z3-counterexample`)
- `skills/` (`jaika-haness`, `jaika-rattel`)
- `tools/` (`discount_workflow.py`, `rattel_ai_assist.py`, `start_demo.py`)
- Root files: `.gitignore`, `README.md`, `THREAT_MODEL.md`, `start-demo.ps1`
- Artifact build không backup/không commit: `release-desktop/` (`Jaika`, `Jaika-Windows-x64.zip`), `.demo-runs/`, `.hypothesis/`, `__pycache__/`.

## 5. Conflicts

- **Conflicts đã xử lý:** 0
- **Conflicts chưa xử lý:** 0 (không có repo nào `DIVERGED`)

## 6. Kết quả Secret & Artifact Scan (Phase 5)

- Không phát hiện `.env`, `.pem`, `.key`, `.sqlite`, `.db`, `node_modules`, `.venv`, `__pycache__` hoặc file > 2 MB trong danh sách staged/untracked của 4 repo.
- 1 regex match duy nhất: `rattel_be/tests/test_rattel_be_extended.py:44` -> `'api_key = "supersecret123"\n'` (dữ liệu test giả lập, **false positive**).
- **Kết luận:** Không có secret thật.

## 7. Môi trường Windows & Dependency Versions

- OS: `Windows-11-10.0.26300-SP0`
- Python: `3.14.3` (`[local path]`)
- `z3`: `5.5.0`
- `hypothesis`: `6.179.0`
- `pytest`: `not_installed` (dùng `unittest`)

## 8. Kết quả thực thi ADV-01 → ADV-08 (thực tế trên Windows)

Nguồn dữ liệu thô: [adv_round_results_20261229.json](adv_round_results_20261229.json). Chạy qua wrapper tạm (bắt `PermissionError` của trust gate trên `ADV-05`, không chỉnh sửa mã nguồn repo hay corpus).

| Finding | Trạng thái | Bằng chứng thực tế (`rattel_be@2b2d2d1`, `haness_be@68080d8`) |
|---|---|---|
| `ADV-01` | `PARTIAL` | 6/6 bypass trả `NO_PATTERN_DETECTED` (không còn `PROVEN_ABSENT`); `trivial_tautology_contract` trả `passed=false, violations=1`; **còn lỗi**: `invalid_non_callable_requires` vẫn trả `passed=true, violations=0`. |
| `ADV-02` | `PARTIAL / GATED` | `passed=false` (không còn false pass), nhưng bị chặn bởi `Untrusted project` gate trước khi chạy fixture nên chưa xác nhận `kind="fail"` cho `ModuleNotFoundError`. |
| `ADV-03` | `OPEN` | `_run_plan` vẫn trả `kind="skip"`, `detail="Timed out after 1s."`. |
| `ADV-04` | `OPEN` | `@contract(forbids=("filesystem_write",))` với `os.mkdir` vẫn trả `blocked=false`, `dir_created_on_disk=true`, `result="NO EXCEPTION"`. |
| `ADV-05` | `MITIGATED (fail-closed)` | `fuzz_project` chặn bởi trust gate (`PermissionError: Project execution requires an exact absolute RATTEL_TRUSTED_PROJECT set by the operator.`), `targets_tested=0`, `dir_created_during_fuzz=false`, `passed=false`. |
| `ADV-06` | `OPEN / SMOKE_ONLY` | Test AST sinh tự động vẫn trả `unittest_rc=0` (`Ran 4 tests in 0.003s — OK`) trên code lỗi cố ý (`add` trả `-999999`). |
| `ADV-07` | `PASS` | `http_status=200`, `passed=false`, `spec_hash_matched=true`, `has_source_hashes_in_report=true`, report có `spec_evaluation`, `quality_gate`, `evidence`, `smt`. |
| `ADV-08` | `PASS` | Repo không manifest chứa `index.ts` trả `passed=false` (không còn silent pass). |

## 9. Regression test & giới hạn đã biết

- **Regression suite cũ (trước khi đồng bộ, từ `ADV_REGRESSION_REPORT.md`):** 112/112 test Rattel đạt, 5/5 `test_run_task.py` Haness đạt. Lưu ý: lượt này không chạy lại toàn bộ 112 test vì source giữa lúc backup và sau commit không thay đổi nội dung byte nào; kết quả kiểm tra mới nhất là bộ `ADV-01..ADV-08` ở Mục 8.
- **Giới hạn đã biết:**
  - `ADV-01` (`invalid_non_callable_requires`), `ADV-03` (timeout masked as skip), `ADV-04` (`os.mkdir` audit hook), `ADV-06` (weak AST smoke test) vẫn mở và cần xử lý ở vòng sửa lỗi tiếp theo.
  - `audit_adversarial_portable.py` gốc chưa bắt `PermissionError` của trust gate ở `ADV-05` (và có `SyntaxWarning: "\J"` trong docstring trên Python 3.14).
  - Các thư mục cấp gốc (`desktop/`, `docs/rsvs/`, `examples/`, `skills/`, `tools/`) chưa nằm trong Git repo nào.
  - Backup `[local path]` được giữ nguyên, không xóa.
