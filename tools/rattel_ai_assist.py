"""AI-assisted triage and test proposals for reviewed local projects for Rattel (AI proposes, Rattle judges)."""
from __future__ import annotations

import ast
import hashlib
import os
import tempfile
import threading
import time
import queue
import difflib
import json
import re
from pathlib import Path
from typing import Any, Callable

from discount_workflow import codex_response, gemini_response
from rattel_verify.project_runner import inventory_project
from rattel_verify.security import approve_ai_context, mask_secrets
from rattel_verify.stack_detector import detect_stack, detect_test_file_patterns, pick_test_file_path

TRIVIAL_TEST_RE = re.compile(
    r"expect\s*\(\s*true\s*\)\s*\.\s*toBe\s*\(\s*true\s*\)"
    r"|assert\.strictEqual\s*\(\s*true\s*,\s*true\s*\)"
    r"|assert\s+True\b"
    r"|self\.assertTrue\s*\(\s*True\s*\)"
    r"|\.skip\s*\("
    r"|@unittest\.skip",
    re.IGNORECASE,
)


def _call_ai(prompt: str, *, provider: str = "gemini", model: str = "", api_key: str = "") -> str:
    approve_ai_context(prompt)
    if hashlib.sha256(prompt.encode("utf-8")).hexdigest() not in os.getenv("RATTEL_APPROVED_AI_CONTEXTS", "").split(","):
        raise ValueError("CONTEXT_EXPANSION_DENIED")
    if provider == "gemini":
        return gemini_response(prompt, model=model, api_key=api_key)
    return codex_response(prompt, model=model, api_key=api_key)


def _build_triage_prompt(report: dict[str, Any]) -> str:
    items = report.get("items") or []
    problems = [i for i in items if i.get("kind") in ("fail", "warn")]
    snippets: list[str] = []
    budget = 10_000
    for item in problems[:10]:
        chunk = f"[{str(item.get('kind')).upper()} · {item.get('scope')}] {item.get('title')}\n{mask_secrets(str(item.get('detail') or ''))[:1800]}"
        if len(chunk) > budget:
            break
        snippets.append(chunk)
        budget -= len(chunk)
    joined = "\n\n".join(snippets) or "Không có lỗi hoặc cảnh báo nào."
    return (
        "Bạn là kỹ sư QA/DevOps. Hãy đọc kết quả chạy Rattel dưới đây và trả lời ngắn gọn bằng TIẾNG VIỆT:\n"
        "1. Phân loại từng lỗi (chọn 1: Lỗi logic code thật / Lỗi môi trường hoặc rate-limit / Lỗi cấu hình hoặc test runner).\n"
        "2. Nguyên nhân gốc (1-2 câu mỗi lỗi).\n"
        "3. Cách sửa cụ thể.\n"
        "Không bịa thông tin ngoài log.\n\n"
        f"Dự án: {report.get('project')} · Trạng thái: {report.get('verification_level')}\n\n"
        f"{joined}"
    )


def triage_rattel_report(
    report: dict[str, Any],
    *,
    provider: str = "gemini",
    model: str = "",
    api_key: str = "",
) -> str:
    """Return concise Vietnamese root-cause triage for FAIL/WARN items."""
    problems = [i for i in (report.get("items") or []) if i.get("kind") in ("fail", "warn")]
    if not problems:
        return "Không có lỗi hoặc cảnh báo nào cần phân tích nguyên nhân gốc."
    prompt = _build_triage_prompt(report)
    return _call_ai(prompt, provider=provider, model=model, api_key=api_key)


def _has_real_assertion(code: str, runner: str | None) -> bool:
    if runner in ("jest", "vitest", "mocha"):
        return bool(re.search(r"\b(expect|assert)\s*[.(]", code))
    if runner == "node_test":
        return bool(re.search(r"\bassert\s*\.\s*\w+\s*\(", code))
    return bool(re.search(r"\b(assert|self\.assert\w+)\b", code))


def validate_generated_test(code: str, runner: str | None) -> tuple[bool, str]:
    """Anti-trivial gate: reject empty, skipped, or fake-passing AI-generated tests."""
    stripped = code.strip()
    if len(stripped) < 40:
        return False, "File test quá ngắn hoặc rỗng."
    if TRIVIAL_TEST_RE.search(stripped):
        return False, "Bị chặn bởi anti-trivial gate (có assertion giả hoặc skip)."
    if not _has_real_assertion(stripped, runner):
        return False, "Không tìm thấy assertion thực sự trong file test AI sinh."
    return True, "OK"


def _strip_code_fence(text: str) -> str:
    raw = text.strip()
    m = re.match(r"^```[A-Za-z0-9_-]*\s*\n(.*)\n```\s*$", raw, re.DOTALL)
    return m.group(1).strip() if m else raw


def _pick_source_candidates(root: Path, files: list[str], language: str, limit: int = 3) -> list[tuple[str, str]]:
    exts = {".py"} if language == "python" else {".ts", ".js", ".mjs"}
    candidates: list[tuple[str, str]] = []
    for rel in files:
        norm = rel.replace("\\", "/")
        if re.search(r"(^|/)(tests?|__tests__|spec|node_modules|dist|build|coverage|api)(/|$)|\.(test|spec|d)\.", norm, re.I):
            continue
        p = root / rel
        if p.suffix.lower() not in exts:
            continue
        if not (norm.startswith(("src/", "lib/", "utils/", "app/")) or "/" not in norm):
            continue
        try:
            from rattel_verify.security import read_approved_ai_source
            text = read_approved_ai_source(root, rel)
        except (ValueError, OSError):
            continue
        if not (200 <= len(text) <= 8_000):
            continue
        if language in ("ts", "js") and re.search(r"""from\s+["'](?:node:)?(?:fs|child_process|http|react|react-native|expo)""", text):
            continue
        if language in ("ts", "js") and not re.search(r"\bexport\s+(?:function|const)\b", text):
            continue
        if language == "python" and not re.search(r"^\s*def\s+[a-zA-Z_]\w*\s*\(", text, re.M):
            continue
        candidates.append((norm, mask_secrets(text)))
        if len(candidates) >= limit:
            break
    return candidates


def _count_command_tests(report: dict[str, Any]) -> tuple[int, int, int]:
    total = passed = failed = 0
    for item in report.get("items") or []:
        if item.get("scope") != "command":
            continue
        tr = item.get("test_result") or {}
        if tr.get("parsed_ok"):
            total += int(tr.get("total") or 0)
            passed += int(tr.get("passed") or 0)
            failed += int(tr.get("failed") or 0)
    return total, passed, failed


def _average_coverage(report: dict[str, Any]) -> float | None:
    vals = []
    for item in report.get("items") or []:
        if item.get("scope") != "command":
            continue
        cov = (item.get("test_result") or {}).get("coverage")
        if isinstance(cov, dict) and cov.get("TOTAL") is not None:
            vals.append(float(cov["TOTAL"]))
    return round(sum(vals) / len(vals), 2) if vals else None


def provider_call(fn, cancelled, timeout=300):
    """Discard late replies. Worker threads have no access to the temporary test copy."""
    replies = queue.Queue()
    def invoke():
        try:
            replies.put((True, fn()))
        except Exception as exc:
            replies.put((False, exc))
    if cancelled():
        raise InterruptedError("CANCELLED")
    threading.Thread(target=invoke, daemon=True).start()
    deadline = time.monotonic() + timeout
    while not cancelled():
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("PROVIDER_TIMEOUT")
        try:
            ok, value = replies.get(timeout=min(.1, remaining))
        except queue.Empty:
            continue
        if not ok:
            raise value
        return value
    raise InterruptedError("CANCELLED")


def render_cases(payload, candidates):
    # Accept data only. Never import, evaluate or execute provider-supplied code.
    if len(payload) > 16000:
        raise ValueError("Oversized test proposal")
    cases = json.loads(payload)
    if not isinstance(cases, list) or not 1 <= len(cases) <= 8:
        raise ValueError("Expected 1 to 8 cases")
    targets = set()
    for rel, module_text in candidates:
        module = ".".join(Path(rel).with_suffix("").parts)
        if not all(part.isidentifier() for part in module.split(".")):
            continue
        for node in ast.parse(module_text).body:
            if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                targets.add((module, node.name))
    lines = ["import unittest", "import importlib", "", "class GeneratedBoundaryTests(unittest.TestCase):"]
    for i, case in enumerate(cases):
        if not isinstance(case, dict) or set(case) != {"module", "function", "args", "expected"}:
            raise ValueError("Invalid test shape")
        module, name, args = case["module"], case["function"], case["args"]
        if (module, name) not in targets or not isinstance(args, list) or len(args) > 10:
            raise ValueError("Unknown target or unsupported arguments")
        if any(type(x) not in (int, bool, str, type(None)) for x in [*args, case["expected"]]):
            raise ValueError("Only scalar input and output are supported")
        lines.extend([f"    def test_boundary_{i}(self):",
                      f"        subject = getattr(importlib.import_module({module!r}), {name!r})",
                      f"        self.assertEqual(subject(*{args!r}), {case['expected']!r})"])
    return "\n".join(lines)


def boost_tests_with_ai(
    source: Path,
    baseline_report: dict[str, Any],
    output: Path,
    *,
    provider: str = "gemini",
    model: str = "",
    api_key: str = "",
    python_executable: str | None = None,
    project_copy_fn: Callable[[Path, Path], Path],
    execute_suite_fn: Callable[..., tuple[str, dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]],
    on_step: Callable[[int, str, str], None] | None = None,
    cancelled: Callable[[], bool] = lambda: False,
) -> dict[str, Any]:
    """Generate one new edge-case test file in a private copy and accept only if Rattle verifies gain."""
    from rattel_verify.trust import trusted_project, reviewed_copy
    if output.resolve().is_relative_to(source.resolve()):
        raise ValueError("Output directory must be outside source")
    output.mkdir(parents=True, exist_ok=True)
    def finish(status, reason, **fields):
        result = dict(status=status, reason=reason, functional_evidence=False, **fields)
        (output / "decision.json").write_text(json.dumps(minimize(result), ensure_ascii=False, indent=2), encoding="utf-8")
        return result

    if cancelled():
        return finish("SKIPPED", "CANCELLED")
    if not trusted_project(source):
        return finish("SKIPPED", "UNTRUSTED_PROJECT")
    stack = detect_stack(source)
    if stack.language != "python" or not stack.test_runner:
        return finish("SKIPPED", "Unsupported runner")

    files, _, _ = inventory_project(source)
    candidates = _pick_source_candidates(source, files, stack.language, limit=3)
    if not candidates:
        return finish("SKIPPED", "No suitable Python module")

    if on_step:
        on_step(3, "AI viết thêm test biên", ", ".join(rel for rel, _ in candidates))


    src_block = "\n\n".join(f"--- {rel} ---\n{text}" for rel, text in candidates)
    prompt = ("Return ONLY a JSON list of 1-5 boundary examples for public Python functions. "
              "Each object has module (dotted path without .py), function, args (list), expected. "
              "Use only integers, strings, booleans or null. No source code. Base expectations on documented behavior.\n"
              + src_block)
    try:
        proposed = provider_call(lambda: _call_ai(prompt, provider=provider, model=model, api_key=api_key), cancelled)
        generated = render_cases(_strip_code_fence(proposed), candidates)
    except InterruptedError:
        return finish("SKIPPED", "CANCELLED")
    except TimeoutError:
        return finish("SKIPPED", "PROVIDER_TIMEOUT")
    except (ValueError, TypeError, SyntaxError, RecursionError):
        return finish("REJECTED", "INVALID_PROPOSAL")
    except Exception as exc:
        return finish("SKIPPED", type(exc).__name__)

    if cancelled() or not trusted_project(source):
        return finish("SKIPPED", "CANCELLED_OR_TRUST_REVOKED")
    target_rel = "tests/test_rattel_ai_boost.py"
    if (source / target_rel).exists():
        return finish("REJECTED", "Destination already exists")
    diff_file = output / "ai-tests.diff"
    diff_file.write_text("\n".join(difflib.unified_diff([], generated.splitlines(), "/dev/null",
                                                   "b/" + target_rel, lineterm="")) + "\n", encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="review-", dir=output) as folder:
        try:
            workspace = project_copy_fn(source, Path(folder))
        except (ValueError, OSError) as exc:
            return finish("REJECTED", type(exc).__name__, diff_file=str(diff_file))
        if not workspace.resolve().is_relative_to(Path(folder).resolve()) or workspace.resolve() == source.resolve():
            return finish("REJECTED", "Invalid workspace")
        test_path = workspace / target_rel
        test_path.parent.mkdir(parents=True, exist_ok=True)
        with test_path.open("x", encoding="utf-8") as stream:
            stream.write(generated + "\n")
        if on_step:
            on_step(4, "Rattel kiểm tra test biên", target_rel)
        if cancelled():
            return finish("SKIPPED", "CANCELLED", diff_file=str(diff_file))
        try:
            with reviewed_copy(source, workspace):
                new_key, new_report, _, _ = execute_suite_fn(workspace, python_executable, cancel=cancelled)
        except Exception as exc:
            return finish("REJECTED", type(exc).__name__, diff_file=str(diff_file))
        if cancelled() or new_report.get("cancelled") or new_report.get("incomplete_reason") == "CANCELLED":
            return finish("SKIPPED", "CANCELLED", diff_file=str(diff_file), report_id=new_key)
    before_total, before_pass, before_fail = _count_command_tests(baseline_report)
    after_total, after_pass, after_fail = _count_command_tests(new_report)
    before_cov = _average_coverage(baseline_report)
    after_cov = _average_coverage(new_report)

    gained_tests = after_pass > before_pass and after_total > before_total
    no_new_failures = after_fail <= before_fail
    accepted = (gained_tests and no_new_failures and new_report.get("test_status") == "PASS" and new_report.get("quality_gate") == "PASS"
                and after_pass - before_pass >= generated.count("    def test_boundary_"))
    result = {
        "functional_evidence": False,
        "status": "ACCEPTED" if accepted else "REJECTED",
        "test_file": target_rel,
        "workspace_retained": False,
        "diff_file": str(diff_file),
        "report_id": new_key,
        "before": {"total": before_total, "passed": before_pass, "failed": before_fail, "coverage": before_cov},
        "after": {"total": after_total, "passed": after_pass, "failed": after_fail, "coverage": after_cov},
        "reason": (
            f"Đã thêm test thật: {before_pass}/{before_total} → {after_pass}/{after_total}"
            + (f" · cov {before_cov}% → {after_cov}%" if before_cov is not None and after_cov is not None else "")
            if accepted
            else f"Test AI chưa đạt điều kiện nhận (trước {before_pass}/{before_total}, sau {after_pass}/{after_total}, fail {before_fail}→{after_fail})."
        ),
    }

    (output / "decision.json").write_text(json.dumps(minimize(result), ensure_ascii=False, indent=2), encoding="utf-8")
    return result
