> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# JAIKA — DEAD CODE & TECHNICAL DEBT AUDIT

- **Phạm vi:** `rattel_be/rattel_verify`, `haness_be/ns_harness`, `desktop/`, `tools/`.
- **Chế độ:** Read-only (không xóa hoặc chỉnh sửa runtime source).

## Kết quả quét

| Hạng mục | `rattel_be` | `haness_be` | `desktop/` & `tools/` |
|---|---:|---:|---:|
| Empty files | 0 | 0 | 0 |
| `CONFIRMED_UNUSED` modules | 0 | 0 | 0 |
| `POSSIBLY_UNUSED` modules | 0 | 0 | 1 (`desktop/test_rc_boost.py`) |
| Hardcoded `[local path]` paths trong source | 0 | 0 | 0 |
| `print()` ngoài CLI/tools | 1 (`rattel_verify/fuzzer.py:411`) | 0 | 0 |

## Đánh giá chi tiết

1. **`rattel_be/rattel_verify/fuzzer.py:411` (`print(json.dumps(...))`)** — **`IN_USE`**: đây là stdout JSON có cấu trúc từ subprocess fuzzer cách ly, **không phải** debug print.
2. **`desktop/test_rc_boost.py`** — **`IN_USE` (test script)**: script kiểm thử, không phải production dead code. Không xóa.
3. **Nợ kỹ thuật nhỏ (cho v0.3):**
   - `desktop/`, `docs/`, `examples/`, `skills/`, `tools/` vẫn nằm ngoài Git repository (hiện lưu bằng `DESKTOP_TOOLS_SOURCE.zip` và backup local).
   - `adversarial-corpus/audit_adversarial_portable.py:4` có `SyntaxWarning: "\J"` trên Python 3.14 (giữ nguyên không sửa để bảo toàn corpus gốc).
