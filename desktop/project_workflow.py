"""Run Rattel before and after a scoped Codex repair in a private project copy."""
import difflib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from discount_workflow import codex_response, gemini_response
from rattel_verify.history import diff_path, save_report
from rattel_verify.project_runner import inspect_project, inventory_project, TEST_FILE_RE, _run_plan
from rattel_verify.security import is_sensitive_path, mask_secrets


def find_python_executable(source: Path) -> str | None:
    """Return project venv Python (.venv or venv) if present."""
    for folder in (".venv", "venv"):
        candidate = source / folder / "Scripts" / "python.exe"
        if candidate.is_file():
            return str(candidate)
        posix_candidate = source / folder / "bin" / "python"
        if posix_candidate.is_file():
            return str(posix_candidate)
    return None


def project_copy(source, runs):
    source = source.resolve(strict=True)
    if not source.is_dir() or runs.resolve().is_relative_to(source):
        raise ValueError("Chọn thư mục dự án cụ thể, bên ngoài thư mục chứa các lượt chạy.")
    runs.mkdir(parents=True, exist_ok=True)
    target = Path(tempfile.mkdtemp(prefix="project-", dir=runs)) / source.name

    def ignore(directory, names):
        excluded = {
            ".git", ".venv", "venv", "__pycache__", ".demo-runs",
            ".pytest_cache", ".rattel", ".codex",
            "node_modules", "dist", "build", "target", "coverage",
        }
        return [name for name in names if name.lower() in excluded or is_sensitive_path(name)
                or name.lower().endswith((".pem", ".key", ".pfx", ".p12"))
                or (Path(directory) / name).is_symlink() or (Path(directory) / name).is_junction()]

    shutil.copytree(source, target, ignore=ignore)

    # Link root node_modules via directory junction on Windows (or symlink on POSIX)
    # so Node/Jest/Vitest tests still run without duplicating hundreds of MB.
    src_nm = source / "node_modules"
    dst_nm = target / "node_modules"
    if src_nm.is_dir() and not dst_nm.exists():
        if os.name == "nt":
            subprocess.run(
                ["cmd.exe", "/d", "/c", "mklink", "/J", str(dst_nm), str(src_nm)],
                capture_output=True,
                check=False,
            )
        else:
            try:
                dst_nm.symlink_to(src_nm, target_is_directory=True)
            except OSError:
                pass
    return target


def proof_check(root, target):
    from rattel_verify.trust import trusted_project
    if not trusted_project(root):
        return dict(scope="proof", kind="skip", title="External proof", detail="Untrusted project")
    if target:
        if not re.fullmatch(r"//[\w./-]*:[\w.-]+", target):
            raise ValueError("Target Bazel phải có dạng //package:name hoặc //:name.")
        name = f"Bazel build {target}"
        cmd = [shutil.which("bazel") or shutil.which("bazelisk") or "bazel", "build", target]
    elif (root / "antt-project.json").is_file():
        name = "AnTT · antt check src"
        cmd = ["antt", "check", "src"]
    else:
        return dict(scope="proof", kind="skip", title="Chứng minh chưa chạy",
                    detail="Chưa có antt-project.json ở thư mục gốc hoặc target Rattle được chọn.")
    item = _run_plan(dict(name=name, cmd=cmd, cwd=root), timeout_s=300)
    item["scope"] = "proof"
    return item


def execute_suite(root, interpreter, *, check_proof=None, target="", profile="STANDARD", cancel=None):
    report = inspect_project(root, profile=profile, cancel=cancel, persist_history=False, python_executable=interpreter)
    commands = [item for item in report["items"] if item["scope"] == "command"]
    skipped = [item for item in commands if item["kind"] == "skip"]
    if not commands or skipped:
        report["passed"] = False
    if check_proof:
        check_proof()
        proof = (dict(scope="proof", kind="skip",title="External proof", detail="QUICK profile")
                 if profile == "QUICK" else proof_check(root, target))
        report["items"].append(proof)
        failure = any(item["kind"] == "fail" for item in report["items"])
        incomplete = report.get("quality_gate") == "INCOMPLETE" or (report["smt"]["status"] in ("INCOMPLETE", "UNAVAILABLE") and report["smt"]["functions"]) or not commands or skipped or (proof["kind"] == "skip" and
                     (target or (root / "antt-project.json").is_file()))
        report["verification_status"] = "FAIL" if failure else ("Chưa đủ" if incomplete else "PASS")
        report["passed"] = report["verification_status"] == "PASS"
        report["quality_gate"] = "INCOMPLETE" if incomplete and not failure else report["verification_status"]
        if not report["passed"]:
            report["verification_level"] = report["quality_gate"]
    report_id = save_report(report).stem
    return report_id, report, commands, skipped


def editable_files(root):
    files, _, _ = inventory_project(root)
    return [name for name in files if not TEST_FILE_RE.search(name)
            and not re.search(r"(_test\.go$|(?:^|/)(?:conftest\.py|.*Tests?\.cs)$)", name, re.I)]


def repair(workspace, files, instruction, *, destination=None, codex_options=None, record_context=None):
    sources = {}
    context = []
    manifest = {}
    remaining = 24000
    # Prioritize files mentioned in the failure log/instruction before filling the 24 KB budget.
    instr_lower = (instruction or "").lower()
    ordered_files = sorted(
        files,
        key=lambda name: (
            0 if (name.lower() in instr_lower or Path(name).name.lower() in instr_lower) else 1,
            name,
        ),
    )
    for name in ordered_files:
        path = workspace / name
        if path.stat().st_size > 1_000_000:
            manifest[name] = "Bỏ qua · vượt 1 MB"
            continue
        try:
            from rattel_verify.security import read_approved_ai_source
            text = read_approved_ai_source(workspace, name)
        except (ValueError, OSError):
            manifest[name] = "Bỏ qua · không phải UTF-8"
            continue
        sources[name] = text
        if len(text) <= remaining:
            manifest[name] = "Trong prompt"
            context.append(f"--- {name} ---\n{mask_secrets(text)}")
            remaining -= len(text)
        else:
            manifest[name] = "Bỏ qua · vượt ngân sách 24.000 ký tự"
    prompt = (
        'Implement the requested change using only the approved source supplied below. '
        'Return only a JSON array of exact replacements: [{"path":"relative/path","old":"unique text","new":"replacement"}]. '
        'Use only existing implementation files; preserve tests, public behavior and test discovery. '
        'Do not write files or run tests yourself.\nRequest and evidence:\n' + instruction + '\n' + '\n'.join(context)
    )
    if record_context:
        record_context(manifest)
    opts = dict(codex_options or {})
    provider = opts.pop("provider", "codex")
    if provider == "gemini":
        response = gemini_response(prompt, workspace, **opts)
    else:
        response = codex_response(prompt, workspace, **opts)
    payload = json.loads(response.removeprefix("```json").removeprefix("```").removesuffix("```").strip())
    if not isinstance(payload, list) or not payload:
        raise ValueError("Codex chưa đề xuất thay đổi mã.")
    updates = {}
    for edit in payload:
        if not isinstance(edit, dict):
            raise ValueError("Định dạng bản sửa Codex không hợp lệ.")
        name, old, new = (edit.get(key) for key in ("path", "old", "new"))
        if not all(isinstance(x, str) for x in (name, old, new)) or name not in sources:
            raise ValueError("Codex đề xuất đường dẫn ngoài phạm vi mã nguồn.")
        text = updates.get(name, sources[name]).replace("\r\n", "\n")
        old = old.replace("\r\n", "\n")
        if not old or text.count(old) != 1:
            raise ValueError(f"Không tìm được duy nhất đoạn cần sửa trong {name}.")
        updated = text.replace(old, new.replace("\r\n", "\n"), 1)
        updates[name] = updated.replace("\n", "\r\n") if "\r\n" in sources[name] else updated
    diffs = []
    for name, updated in updates.items():
        if updated != sources[name]:
            lines = difflib.unified_diff(mask_secrets(sources[name]).splitlines(),
                                         mask_secrets(updated).splitlines(), name, name, lineterm="")
            diffs.append((name, list(lines)))
    if not diffs:
        raise ValueError("Đề xuất của Codex không thay đổi mã.")
    for name, _ in diffs:
        path = (destination or workspace) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(updates[name].encode("utf-8"))
    return diffs


def run_project(source, runs, step, *, codex_options=None):
    step(1, "Sao chép dự án", str(source))
    root = project_copy(source, runs)
    step(2, "Xác định phạm vi sửa", str(root))
    editable = editable_files(root)
    interpreter = find_python_executable(source)
    step(3, "Chạy test ban đầu", "Rattel tự nhận diện bộ test.")
    first, initial, commands, skipped = execute_suite(root, interpreter)
    step(4, "Đọc kết quả ban đầu", f"Báo cáo #{first}")
    if not commands or skipped:
        raise RuntimeError("Chưa chạy được đầy đủ bộ test. Xem Log đã chọn tại Lịch sử Rattel. " +
                           "; ".join(i["detail"][:300] for i in skipped))
    failed = [i for i in initial["items"] if i["kind"] == "fail" and i["scope"] in ("command", "z3")]
    if not failed:
        if not initial["passed"]:
            raise RuntimeError("Rattel phát hiện lỗi phân tích tĩnh. Xem log để biết chi tiết.")
        for number, title in enumerate(["Bỏ qua sửa mã", "Giữ nguyên mã", "Dùng kết quả ban đầu", "Tổng kết"], 5):
            step(number, title, "Các bộ test đã đạt từ đầu.")
        return first, "PASS · các test đã đạt từ đầu."
    if not editable:
        raise RuntimeError("Chưa tìm thấy file mã nguồn có thể sửa.")
    step(5, "Codex phân tích log và đề xuất sửa", ", ".join(i["title"] for i in failed))
    changes = repair(root, editable, "Fix the implementation. Preserve the contract decorators, "
                     "signatures, and tests. Resolve these failures:\n" +
                     "\n".join(i["title"] + "\n" + i["detail"] for i in failed), codex_options=codex_options)
    step(6, "Đối chiếu mã đã sửa", ", ".join(name for name, _ in changes))
    step(7, "Chạy lại bộ test", str(root))
    last, final, rerun, skipped = execute_suite(root, interpreter)
    if [c["title"] for c in rerun] != [c["title"] for c in commands]:
        raise RuntimeError("Danh sách bộ test đã thay đổi.")
    payload = {"file": ", ".join(n for n, _ in changes), "source": f"Bản sao đã sửa: {root}",
               "lines": [line for _, lines in changes for line in lines]}
    if initial["smt"]["status"] == "COUNTEREXAMPLE":
        payload["source"] += f"\nZ3: COUNTEREXAMPLE → {final['smt']['status']}"
    out = diff_path(first, last)
    temp = out.with_suffix(".tmp")
    from rattel_verify.security import minimize
    temp.write_text(json.dumps(minimize(payload), ensure_ascii=False), encoding="utf-8")
    temp.replace(out)
    verdict = "PASS" if final["passed"] and not skipped else "FAIL"
    step(8, "So sánh log và diff", f"FAIL → {verdict} · #{first} → #{last}")
    return last, f"FAIL → {verdict} · {len(changes)} file đã sửa trên bản sao."

