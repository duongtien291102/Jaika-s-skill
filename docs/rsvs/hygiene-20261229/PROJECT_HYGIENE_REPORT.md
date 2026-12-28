> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# JAIKA — PROJECT HYGIENE REPORT

- **Trạng thái cuối:** **`REVIEW_REQUIRED`** *(chế độ **READ-ONLY** — không xóa bất kỳ file nào trong lúc Codex hoàn tất v0.2 release `release-20261229014507`)*.
- **Tổng dung lượng trước cleanup:** **`1,185.44 MB`** (`274.97 MB` workspace + `910.47 MB` backups).
- **Tổng dung lượng sau cleanup:** **`1,185.44 MB`** (chưa xóa gì ở lượt read-only này).
- **Dung lượng thực tế đã giải phóng:** **`0 MB`**.
- **Dung lượng có thể giải phóng thêm:**
  - `SAFE_TO_DELETE` (sau khi Codex ngừng thao tác): **`2.21 MB`** (`__pycache__`, `.demo-runs`, `.hypothesis`).
  - `REVIEW_REQUIRED` (cần Product Owner phê duyệt): **`~372.44 MB`** (`release-desktop/` cũ, duplicate `Jaika-Windows-x64.zip`, `build1/`, duplicate `phonebox.bundle`, duplicate `coverage.cobertura.xml` trong `phonebox`).

## 1. Phân bố dung lượng

### Workspace (`[local path]` — `3,613` file, `274.97 MB`)
| Thư mục | Số file | Dung lượng (MB) | Phân loại |
|---|---:|---:|---|
| `release-desktop/` | 255 | 163.85 | `REVIEW_REQUIRED` *(build cũ `Jaika.exe` SHA `043e0bf7...`)* |
| `phonebox/` | 2,277 | 104.46 | `PROTECTED` *(chứa 2 file `coverage.cobertura.xml` trùng nhau `26.12 MB` → `REVIEW_REQUIRED`)* |
| `docs/` | 123 | 2.41 | `PROTECTED` *(audit evidence & RSVS)* |
| `rattel_be/` | 318 | 1.77 | `PROTECTED` |
| `haness_be/` | 240 | 1.20 | `PROTECTED` |
| `desktop/` | 19 | 0.43 | `PROTECTED` |
| `rattel_fe/` | 68 | 0.17 | `PROTECTED` |
| `haness_fe/` | 68 | 0.17 | `PROTECTED` |
| `adversarial-corpus/` | 52 | 0.13 | `PROTECTED` |
| `.demo-runs/` | 99 | 0.11 | `SAFE_TO_DELETE` *(sau khi release xong)* |
| `tools/` | 7 | 0.10 | `PROTECTED` |
| `negative-space-thingking/` | 41 | 0.09 | `PROTECTED` |
| `skills/` | 7 | 0.06 | `PROTECTED` |
| `.hypothesis/` | 28 | 0.01 | `SAFE_TO_DELETE` *(sau khi release xong)* |
| `examples/` | 7 | < 0.01 | `PROTECTED` |
| `__pycache__` (37 dirs rải rác) | — | 2.09 | `SAFE_TO_DELETE` *(sau khi release xong)* |

### Backups (`[local path]` — `11,531` file, `910.47 MB`)
| Thư mục | Số file | Dung lượng (MB) | Phân loại |
|---|---:|---:|---|
| `rc-20261229011101/` | 8,678 | 635.50 | Mix: `venv/` (`REGENERATABLE_BUT_REQUIRED`), `rc2/` (`REVIEW_REQUIRED` vì trùng bản release), `build1/` (`REVIEW_REQUIRED`) |
| `release-20261229014507/` | 13 | 113.12 | `PROTECTED` *(v0.2 release)* |
| `rv-20261229005039/` | 2,478 | 106.43 | `REVIEW_REQUIRED` *(checkpoint RV02 cũ)* |
| `RV02-RC1-20261229-013359/` | 76 | 52.49 | `PROTECTED` *(gói bàn giao kiểm toán RC1)* |
| `delta-20261229010037/` | 209 | 2.15 | `REVIEW_REQUIRED` |
| `jaika-checkpoint-20261229-003623/` | 78 | 0.77 | `PROTECTED` *(backup an toàn trước Git sync)* |

## 2. File trùng lặp theo SHA-256 (Phase 3)

| Artifact | SHA-256 | Số bản | Dung lượng/bản | Dung lượng dư |
|---|---|---:|---:|---:|
| `Jaika-Windows-x64.zip` | `c6ca22fc71cd3b4a6aa56ee34329d28ef73e9a745fe0d58e46160e1b70a6bae1` | 3 (`rc2/`, `RV02-RC1-20261229-013359/`, `release-20261229014507/`) | 50.07 MB | **100.14 MB** |
| `phonebox.bundle` | `81e359e05af40f74a5a2bee1f4a878dfb512886b4e92a2159185d48f7403878f` | 2 (`rv-20261229005039/`, `release-20261229014507/`) | 27.26 MB | **27.26 MB** |
| `Jaika.exe` | `9f969a3dd2196a597c1ad36b935afaffe682ad9801916bc45b11dd440f473156` | 2 (`rc2/Jaika/`, `release-20261229014507/`) | 4.87 MB | **4.87 MB** |
| `coverage.cobertura.xml` (`phonebox`) | *(tracked duplicate)* | 2 (`coverage/agent/` & subdir GUID) | 13.06 MB | **13.06 MB** |
| `rattel-adversarial-corpus.zip` | `9ae412fb8b8ee5531c3ad7a476df4f289596bf91a090c240886be5280d5615cd` | 2 (`adversarial-corpus/`, `rv-20261229005039/`) | 0.02 MB | `PROTECTED` |

*(Cũng ghi nhận 2 bản build cũ khác hash: `release-desktop/` `163.85 MB` và `rc-20261229011101/build1/` `~55 MB`.)*
