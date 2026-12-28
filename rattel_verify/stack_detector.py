"""Structured multi-language stack and test-runner detector (read-only, 0 LLM tokens)."""

from __future__ import annotations

import functools
import importlib.util
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_OMIT_DIRS = frozenset({
    "node_modules", ".git", "build", "dist", "bin", "obj", "coverage",
    "__pycache__", ".venv", "venv", "target", "vendor", "pods",
})
_CODE_EXTS = frozenset({".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".cs"})
_TEST_FILE_RE = re.compile(
    r"(?:^|/)(?:tests?|__tests__|spec)/|"
    r"\.(?:test|spec)\.[cm]?[jt]sx?$|"
    r"_test\.go$|"
    r"(?:Tests?|UnitTest\d*)\.cs$|"
    r"(?:^|/)test_[^/]+\.py$",
    re.IGNORECASE,
)


@dataclass
class StackInfo:
    language: str
    framework: str | None
    test_runner: str | None
    test_command: list[str] | None
    manifests: list[str]
    has_tests: bool
    package_manager: str | None
    source_files_count: int
    needs_install: bool = False


def strip_comments(text: str, style: str = "python") -> str:
    """Strip comments from config text before substring/regex matching."""
    if style == "js":
        # Preserve quoted Jest globs, which can contain block-comment delimiters.
        tokens = re.compile(r"""(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)|/\*.*?\*/|//[^\n]*""", re.S)
        return tokens.sub(lambda m: " " if m[0].startswith("/") else m[0], text)
    if style == "ini":
        return "\n".join(line for line in text.splitlines() if not re.match(r"^\s*[;#]", line))
    # Default: python / requirements.txt / toml
    return "\n".join(
        line for line in text.splitlines()
        if line.strip() and not re.match(r"^\s*#", line)
    )


@functools.lru_cache(maxsize=1)
def _is_pytest_installed() -> bool:
    return importlib.util.find_spec("pytest") is not None


def _read_package_json(root: Path) -> dict[str, Any]:
    pkg_path = root / "package.json"
    if not pkg_path.is_file():
        return {}
    try:
        data = json.loads(pkg_path.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _resolve_js_bin(root: Path, runner: str) -> list[str] | None:
    bin_dir = root / "node_modules" / ".bin"
    candidates = (
        [bin_dir / f"{runner}.cmd", bin_dir / runner]
        if os.name == "nt"
        else [bin_dir / runner]
    )
    for path in candidates:
        if path.is_file():
            return [str(path)]
    return None


def _scan_files(root: Path) -> tuple[list[str], list[str], int, bool]:
    manifests: list[str] = []
    rel_files: list[str] = []
    code_count = 0
    has_ts_files = False
    stack: list[Path] = [root]

    while stack:
        current = stack.pop()
        try:
            entries = sorted(current.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for entry in entries:
            if entry.is_symlink():
                continue
            name = entry.name
            if entry.is_dir():
                if name.lower() not in _OMIT_DIRS and not name.startswith("."):
                    stack.append(entry)
                continue
            rel = entry.relative_to(root).as_posix()
            rel_files.append(rel)
            if (
                name in (
                    "package.json", "tsconfig.json", "go.mod", "Cargo.toml",
                    "pyproject.toml", "requirements.txt", "app.json",
                    "metro.config.js", "Podfile",
                )
                or name.endswith(".csproj")
            ):
                manifests.append(rel)
            suffix = entry.suffix.lower()
            if suffix in _CODE_EXTS:
                code_count += 1
            if suffix in (".ts", ".tsx"):
                has_ts_files = True

    return sorted(manifests), rel_files, code_count, has_ts_files


def _detect_package_manager(root: Path) -> str | None:
    if (root / "yarn.lock").is_file():
        return "yarn"
    if (root / "pnpm-lock.yaml").is_file():
        return "pnpm"
    if (root / "package-lock.json").is_file():
        return "npm"
    return None


def detect_stack(root: Path) -> StackInfo:
    """Inspect a project directory (read-only) and return structured StackInfo."""
    resolved = Path(root).resolve()
    if not resolved.is_dir():
        return StackInfo(
            language="unknown",
            framework=None,
            test_runner=None,
            test_command=None,
            manifests=[],
            has_tests=False,
            package_manager=None,
            source_files_count=0,
            needs_install=False,
        )

    manifests, rel_files, code_count, has_ts_files = _scan_files(resolved)
    manifest_names = {Path(m).name for m in manifests}
    pkg = _read_package_json(resolved)
    deps: dict[str, Any] = {}
    for section in ("dependencies", "devDependencies"):
        sec = pkg.get(section)
        if isinstance(sec, dict):
            deps.update(sec)
    test_script = str((pkg.get("scripts") or {}).get("test") or "")

    # Framework detection
    framework: str | None = None
    is_rn = (
        "react-native" in deps
        or ("app.json" in manifest_names and "metro.config.js" in manifest_names)
        or "Podfile" in manifest_names
    )
    if is_rn:
        framework = "react-native"
    elif "package.json" in manifest_names:
        framework = "node"

    # Language detection
    if "tsconfig.json" in manifest_names or has_ts_files:
        language = "ts"
    elif "package.json" in manifest_names:
        language = "js"
    elif "go.mod" in manifest_names:
        language = "go"
    elif "Cargo.toml" in manifest_names:
        language = "rust"
    elif any(m.endswith(".csproj") for m in manifest_names):
        language = "dotnet"
    elif "pyproject.toml" in manifest_names or "requirements.txt" in manifest_names:
        language = "python"
    else:
        language = "unknown"

    # has_tests detection
    has_tests = any(_TEST_FILE_RE.search(f) for f in rel_files)
    if not has_tests and test_script.strip() and "no test specified" not in test_script.lower():
        has_tests = True

    # Test runner & direct binary command detection
    test_runner: str | None = None
    test_command: list[str] | None = None
    needs_install = False

    if language in ("js", "ts") or "package.json" in manifest_names:
        if "jest" in deps or "jest" in test_script.lower() or (framework == "react-native" and "jest" in deps):
            test_runner = "jest"
            bin_cmd = _resolve_js_bin(resolved, "jest")
            test_command = bin_cmd if bin_cmd else None
            if bin_cmd is None:
                needs_install = True
        elif "vitest" in deps or "vitest" in test_script.lower():
            test_runner = "vitest"
            bin_cmd = _resolve_js_bin(resolved, "vitest")
            test_command = [*bin_cmd, "run"] if bin_cmd else None
            if bin_cmd is None:
                needs_install = True
        elif "mocha" in deps or "mocha" in test_script.lower():
            test_runner = "mocha"
            bin_cmd = _resolve_js_bin(resolved, "mocha")
            test_command = bin_cmd if bin_cmd else None
            if bin_cmd is None:
                needs_install = True
        elif "node --test" in test_script:
            test_runner = "node_test"
            test_command = ["node", "--test"]
    elif language == "go":
        test_runner = "go_test"
        test_command = ["go", "test", "./..."]
    elif language == "rust":
        test_runner = "cargo_test"
        test_command = ["cargo", "test"]
    elif language == "dotnet":
        test_runner = "dotnet_test"
        test_command = ["dotnet", "test"]
    elif language == "python":
        has_pytest = False
        if "pyproject.toml" in manifest_names:
            try:
                raw = strip_comments((resolved / "pyproject.toml").read_text(encoding="utf-8-sig", errors="replace"), "python")
                has_pytest = bool(re.search(r"\bpytest\b", raw, re.IGNORECASE))
            except OSError:
                pass
        if not has_pytest and "requirements.txt" in manifest_names:
            try:
                raw = strip_comments((resolved / "requirements.txt").read_text(encoding="utf-8-sig", errors="replace"), "python")
                has_pytest = bool(re.search(r"\bpytest\b", raw, re.IGNORECASE))
            except OSError:
                pass
        if has_pytest:
            test_runner = "pytest"
            test_command = [sys.executable, "-m", "pytest"]
            if not _is_pytest_installed():
                needs_install = True
        else:
            test_runner = "unittest"
            test_command = [sys.executable, "-m", "unittest"]

    return StackInfo(
        language=language,
        framework=framework,
        test_runner=test_runner,
        test_command=test_command,
        manifests=manifests,
        has_tests=has_tests,
        package_manager=_detect_package_manager(resolved),
        source_files_count=code_count,
        needs_install=needs_install,
    )


def _extract_js_array_strings(text: str, key: str) -> list[str] | None:
    m = re.search(rf"{key}\s*:\s*\[([^\]]*)\]", text, re.DOTALL)
    if not m:
        return None
    items = re.findall(r"""["']([^"']+)["']""", m.group(1))
    return items or None


def _extract_js_regex_field(text: str, key: str) -> list[str] | None:
    m = re.search(rf"""{key}\s*:\s*["']([^"']+)["']""", text)
    if m:
        return [m.group(1)]
    return _extract_js_array_strings(text, key)


def _infer_test_dir_from_patterns(patterns: list[str] | None) -> str | None:
    if not patterns:
        return None
    for pat in patterns:
        norm = pat.replace("\\", "/").lstrip("./")
        parts = [p for p in norm.split("/") if p and p not in ("**", "*")]
        for part in parts:
            if any(ch in part for ch in ("*", "?", "(", "[", ".")):
                continue
            return part
    return None


def detect_test_file_patterns(root: Path, test_runner: str | None) -> dict[str, Any]:
    """Detect where a repo's test runner looks for test files from project config."""
    resolved = Path(root).resolve()
    runner = (test_runner or "").strip().lower()

    if runner in ("jest", "vitest", ""):
        for cfg_name in (
            "jest.config.js", "jest.config.ts", "jest.config.mjs",
            "jest.config.cjs", "jest.config.json",
        ):
            cfg_path = resolved / cfg_name
            if not cfg_path.is_file():
                continue
            try:
                raw = cfg_path.read_text(encoding="utf-8-sig", errors="replace")
                if not cfg_name.endswith(".json"):
                    raw = strip_comments(raw, "js")
            except OSError:
                continue
            if cfg_name.endswith(".json"):
                try:
                    data = json.loads(raw)
                    tm = data.get("testMatch") if isinstance(data.get("testMatch"), list) else None
                    tr_raw = data.get("testRegex")
                    tr = [tr_raw] if isinstance(tr_raw, str) else (tr_raw if isinstance(tr_raw, list) else None)
                except json.JSONDecodeError:
                    tm, tr = None, None
            else:
                tm = _extract_js_array_strings(raw, "testMatch")
                tr = _extract_js_regex_field(raw, "testRegex")
            if tm or tr:
                suffix = ".test.ts"
                if tm and any(".spec." in p for p in tm) and not any(".test." in p for p in tm):
                    suffix = ".spec.ts"
                return {
                    "test_dir": _infer_test_dir_from_patterns(tm) or "__tests__",
                    "file_suffix": suffix,
                    "test_match": tm,
                    "test_regex": tr,
                    "source": "jest_config",
                }

        pkg = _read_package_json(resolved)
        jest_sec = pkg.get("jest")
        if isinstance(jest_sec, dict):
            tm = jest_sec.get("testMatch") if isinstance(jest_sec.get("testMatch"), list) else None
            tr_raw = jest_sec.get("testRegex")
            tr = [tr_raw] if isinstance(tr_raw, str) else (tr_raw if isinstance(tr_raw, list) else None)
            if tm or tr:
                return {
                    "test_dir": _infer_test_dir_from_patterns(tm) or "__tests__",
                    "file_suffix": ".test.ts",
                    "test_match": tm,
                    "test_regex": tr,
                    "source": "package_json",
                }

        if runner == "vitest":
            for vcfg in ("vitest.config.ts", "vitest.config.js", "vitest.config.mjs"):
                if (resolved / vcfg).is_file():
                    return {
                        "test_dir": "__tests__",
                        "file_suffix": ".test.ts",
                        "test_match": None,
                        "test_regex": None,
                        "source": "vitest_config",
                    }

        return {
            "test_dir": "__tests__",
            "file_suffix": ".test.ts",
            "test_match": None,
            "test_regex": None,
            "source": "default",
        }

    if runner == "mocha":
        return {
            "test_dir": "test",
            "file_suffix": ".test.js",
            "test_match": None,
            "test_regex": None,
            "source": "default",
        }

    if runner == "go_test":
        return {
            "test_dir": None,
            "file_suffix": "_test.go",
            "test_match": None,
            "test_regex": None,
            "source": "default",
        }

    if runner == "cargo_test":
        return {
            "test_dir": "tests",
            "file_suffix": ".rs",
            "test_match": None,
            "test_regex": None,
            "source": "default",
        }

    if runner == "dotnet_test":
        return {
            "test_dir": None,
            "file_suffix": "Tests.cs",
            "test_match": None,
            "test_regex": None,
            "source": "default",
        }

    if runner in ("pytest", "unittest"):
        for ini_name in ("pytest.ini", "setup.cfg", "pyproject.toml"):
            ini_path = resolved / ini_name
            if not ini_path.is_file():
                continue
            try:
                raw = ini_path.read_text(encoding="utf-8-sig", errors="replace")
            except OSError:
                continue
            m = re.search(r"testpaths\s*=\s*([^\r\n]+)", raw)
            if m:
                first_dir = m.group(1).strip().strip("[]").split()[0].strip("\"',")
                if first_dir:
                    return {
                        "test_dir": first_dir.replace("\\", "/").strip("/"),
                        "file_suffix": "_test.py",
                        "test_match": None,
                        "test_regex": None,
                        "source": "pytest_ini",
                    }
        return {
            "test_dir": "tests",
            "file_suffix": "_test.py",
            "test_match": None,
            "test_regex": None,
            "source": "default",
        }

    return {
        "test_dir": "__tests__",
        "file_suffix": ".test.ts",
        "test_match": None,
        "test_regex": None,
        "source": "default",
    }


def pick_test_file_path(root: Path, patterns: dict[str, Any], spec_id: str) -> str:
    """Choose a relative POSIX path for a generated test file matching repo patterns."""
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", spec_id) or "generated"
    suffix = str(patterns.get("file_suffix") or ".test.ts")
    test_dir = patterns.get("test_dir")
    if test_dir:
        base_dir = str(test_dir).replace("\\", "/").strip("/")
        return f"{base_dir}/{safe_id}{suffix}"
    return f"__tests__/{safe_id}{suffix}"
