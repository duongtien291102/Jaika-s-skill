> Historical evidence · Local identifiers redacted. Use the root release manifest for final status.

# JAIKA — DEPENDENCY AUDIT

## 1. Manifests hiện tại

| Thành phần | Runtime dependencies | Optional dependencies | Đánh giá |
|---|---|---|---|
| `rattel_be/pyproject.toml` | `psutil>=5.9` | `smt = ["z3-solver>=4.13,<6"]`, `deep = ["hypothesis>=6", "z3-solver>=4.13,<6"]` | Sạch, phân tách runtime/optional hợp lý |
| `haness_be/pyproject.toml` | *(none — stdlib only)* | `sdk = ["google-antigravity>=0.1.0"]` | Rất gọn, không dư thừa |
| `dependencies.lock` (RC1 venv) | 13 package pinned (`z3-solver==5.5.0.0`, `psutil==7.2.2`, `hypothesis==6.179.0`, `PySide6_Essentials==6.12.1`, `shiboken6==6.12.1`, `sortedcontainers==2.4.0`, `packaging==26.4`, ...) | Build tools: `pyinstaller==6.22.3`, `pyinstaller-hooks-contrib==2026.11`, `setuptools==84.2.1`, `pefile==2024.8.26`, `altgraph==0.17.5`, `pywin32-ctypes==0.2.3` | `pip check` đạt (`No broken requirements found.`) |

## 2. Khuyến nghị cho v0.3

- Giữ nguyên RC1 venv (`[local path]`) cho tới khi v0.3 tạo venv chuẩn mới.
- Có thể tách `build-requirements.txt` (`pyinstaller`, `setuptools`, `pefile`, `altgraph`, `pywin32-ctypes`) khỏi runtime lockfile nếu muốn giảm kích thước môi trường runtime thuần backend.
