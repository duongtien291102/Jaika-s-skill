"""Eight observable steps for the bundled discount workspace."""

import ast
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from ns_harness.integrity import compare_snapshots, take_snapshot
from ns_harness.policy import ActiveScope
from ns_harness.spec import load_spec
from ns_harness.task_runner import call_rattel_contract_verify, run_task
from rattel_verify.history import save_pricing_diff


def _require_ai_prompt(prompt):
    from rattel_verify.security import approve_ai_context
    approve_ai_context(prompt)
    if hashlib.sha256(prompt.encode("utf-8")).hexdigest() not in os.getenv("RATTEL_APPROVED_AI_CONTEXTS", "").split(","):
        raise ValueError("CONTEXT_EXPANSION_DENIED")


def gemini_response(prompt, workspace=None, *, model="", api_key="", record_model=None):
    _require_ai_prompt(prompt)
    del workspace
    from ns_harness.backends import GeminiRESTBackend

    effective_model = (model or "gemini-2.5-flash").strip()
    effective_key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
    if not effective_key:
        raise RuntimeError("Thiếu GEMINI_API_KEY. Bấm 'Nhập API key' hoặc đặt biến môi trường GEMINI_API_KEY.")
    backend = GeminiRESTBackend(api_key=effective_key)
    if record_model:
        record_model(effective_model)
    try:
        resp = backend.generate(
            role="carbon",
            model=effective_model,
            thinking="medium",
            system_prompt="Return only the requested JSON or expression with no extra prose.",
            messages=[{"role": "user", "content": prompt}],
        )
    except Exception as exc:
        msg = str(exc)
        if effective_key and effective_key in msg:
            msg = msg.replace(effective_key, "[REDACTED]")
        raise RuntimeError(f"Gemini API thất bại ({effective_model}): {msg}") from exc
    return resp.text.strip()


def codex_response(prompt, workspace=None, *, model="", api_key="", record_model=None):
    _require_ai_prompt(prompt)
    cli = shutil.which("codex.exe") or shutil.which("codex")
    if not cli:
        raise RuntimeError("Cần cài Codex CLI và chạy codex login.")
    with tempfile.TemporaryDirectory() as folder:
        output = Path(folder) / "response.txt"
        env = os.environ.copy()
        if api_key:
            env["CODEX_API_KEY"] = api_key
        proc = subprocess.run(
            [cli, "exec", *(["--model", model] if model else []), "--ephemeral", "--ignore-user-config", "--skip-git-repo-check", "--sandbox", "read-only",
             "--output-last-message", str(output), "-"],
            cwd=workspace or folder, env=env, input=prompt, text=True, encoding="utf-8", errors="replace",
            capture_output=True, timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if record_model:
            header = (proc.stderr or "").split("--------", 2)
            model_line = re.search(r"(?m)^model:\s*([\w./:-]+)\s*$", header[1]) if len(header) > 1 else None
            if model_line:
                record_model(model_line.group(1))
        if proc.returncode or not output.is_file():
            diagnostic = proc.stderr.lower()
            reason = next((label for token, label in (
                ("429", "giới hạn lượt gọi"), ("quota", "giới hạn sử dụng"),
                ("401", "phiên đăng nhập bị từ chối"), ("403", "yêu cầu bị từ chối"),
                ("timed out", "hết thời gian kết nối"), ("stream disconnected", "mất kết nối"),
                ("model", "lỗi CLI hoặc model")) if token in diagnostic), "CLI không trả kết quả")
            raise RuntimeError(f"Codex exec thất bại (exit {proc.returncode}) · {reason}.")
        return output.read_text(encoding="utf-8").strip()


def codex_guard(source, failure, **codex_options):
    prompt = (
        "Fix the invalid discount guard in this Python sample based on the failing test. "
        "Return ONLY one Python boolean expression replacing 'pct < 0'. Use pct, integer "
        "literals, comparisons and boolean operators. Do not run tools.\n"
        f"{source}\n{failure}"
    )
    expr = codex_response(prompt, **codex_options).strip("`").strip()
    tree = ast.parse(expr, mode="eval")
    allowed = (ast.Expression, ast.Compare, ast.BoolOp, ast.UnaryOp, ast.Not, ast.And, ast.Or,
               ast.Lt, ast.Gt, ast.LtE, ast.GtE, ast.Eq, ast.NotEq, ast.Name, ast.Load, ast.Constant)
    for node in ast.walk(tree):
        if (not isinstance(node, allowed) or isinstance(node, ast.Name) and node.id != "pct"
                or isinstance(node, ast.Constant) and type(node.value) is not int):
            raise ValueError("Codex trả về điều kiện ngoài phạm vi của bài mẫu.")
    return ast.unparse(tree)


def new_workspace(root, runs=None):
    runs = runs or root / ".demo-runs"
    runs.mkdir(parents=True, exist_ok=True)
    workspace = Path(tempfile.mkdtemp(dir=runs, prefix="discount-")) / "workspace"
    shutil.copytree(root / "examples" / "discount", workspace,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    path = workspace / "specs" / "discount.json"
    spec = json.loads(path.read_text(encoding="utf-8"))
    spec["workspace_root"] = str(workspace)
    path.write_text(json.dumps(spec, indent=2), encoding="utf-8")
    return workspace


def verify(workspace, spec, filename, local=False):
    if local:
        from rattel_verify.project_runner import inspect_project

        current = load_spec(workspace / "specs/discount.json", workspace)
        if current.spec_hash != spec.spec_hash:
            raise RuntimeError("Spec đã thay đổi trong khi chạy.")
        inspected = inspect_project(workspace)
        if not inspected.get("history_id"):
            raise RuntimeError("Không lưu được báo cáo vào lịch sử Rattel.")
        report = {"passed": inspected["passed"], "spec_hash_matched": True,
                  "task_id": spec.task_id, "spec_hash": spec.spec_hash, "inspect_report": inspected}
    else:
        report, error = call_rattel_contract_verify(
            task_id=spec.task_id, spec_hash=spec.spec_hash, workspace_root=workspace)
        if error:
            raise RuntimeError(error)
    path = workspace.parent / filename
    path.write_text(json.dumps({"passed": report["passed"], "verify_report": report},
                               ensure_ascii=False, indent=2), encoding="utf-8")
    tests = [item for item in report["inspect_report"]["items"]
             if item["title"] == "python unittest discover"]
    if len(tests) != 1 or not report["spec_hash_matched"]:
        raise RuntimeError(f"Thiếu kết quả unittest hoặc spec không khớp. Xem {path}")
    return report, tests[0]


def run(workspace, mode, step, backend=None, *, local=False, codex_options=None):
    step(1, "Đọc yêu cầu sửa hàm giảm giá", str(workspace))
    spec = load_spec(workspace / "specs/discount.json", workspace)
    step(2, "Chốt phạm vi sửa", ", ".join(spec.allowed_paths))
    scope = ActiveScope.from_spec(spec)
    pricing = workspace / "demo_pricing.py"
    source = pricing.read_text(encoding="utf-8")
    before = take_snapshot(workspace)
    step(3, "Chạy bộ test ban đầu", "Rattel · python unittest discover")
    initial, failed = verify(workspace, spec, "fail.json", local)
    if initial["passed"] or failed["kind"] != "fail" or "ValueError not raised" not in failed["detail"]:
        raise RuntimeError("Bản mẫu chưa tái hiện lỗi giảm giá 150%.")
    case = "test_reject_over_100"
    if not re.search(rf"^{case} .* \.\.\. FAIL$", failed["detail"], re.M):
        raise RuntimeError("Log thiếu kết quả FAIL của test biên.")
    step(4, "Xác định test lỗi", f"{case} · AssertionError: ValueError not raised")
    if mode == "live":
        step(5, "Gemini lập kế hoạch và sửa code", "Đầu vào gồm mã nguồn, phạm vi và log FAIL.")
        repair = run_task(spec_id=spec.task_id, workspace_root=workspace, use_demo=False,
                          backend=backend, call_rattel=False, run_tests=True,
                          prompt=f"Fix the failing discount test. Edit only demo_pricing.py.\n{source}\n{failed['detail']}")
        if not repair["passed"]:
            raise RuntimeError(f"Haness chưa sửa được lỗi · {repair['mode']} · {repair.get('report_path', '')}")
    elif mode == "codex":
        step(5, "Codex đề xuất điều kiện sửa", "Gọi Codex CLI để kiểm tra điều kiện giới hạn phần trăm.")
        guard = codex_guard(source, failed["detail"], **(codex_options or {}))
        if source.count("if pct < 0:") != 1:
            raise RuntimeError("Không tìm thấy điều kiện cần sửa.")
        pricing.write_text(source.replace("if pct < 0:", f"if {guard}:"), encoding="utf-8")
    else:
        step(5, "Áp dụng bản sửa demo", "Sửa điều kiện giới hạn phần trăm trong demo_pricing.py.")
        if source.count("if pct < 0:") != 1:
            raise RuntimeError("Không tìm thấy điều kiện cần sửa trong bản mẫu.")
        pricing.write_text(source.replace("if pct < 0:", "if not 0 <= pct <= 100:"), encoding="utf-8")
    step(6, "Đối chiếu các file đã đổi", "Kiểm tra spec, mã nguồn và các file test.")
    delta = compare_snapshots(before, take_snapshot(workspace), scope)
    if not delta.passed or delta.modified != ["demo_pricing.py"]:
        raise RuntimeError(f"Thay đổi không khớp phạm vi: {delta.to_dict()}")
    step(7, "Chạy lại cùng bộ test", "Rattel · python unittest discover")
    updated = pricing.read_text(encoding="utf-8")
    final, tested = verify(workspace, spec, "after.json", local)
    first_id = initial["inspect_report"].get("history_id")
    last_id = final["inspect_report"].get("history_id")
    if first_id and last_id:
        save_pricing_diff(first_id, last_id, source, updated, "Ghi nhận trước mỗi lượt test.")
    step(8, "So sánh kết quả", f"{case} · FAIL → " +
         ("PASS" if re.search(rf"^{case} .* \.\.\. ok$", tested["detail"], re.M) else "chưa đạt"))
    if not (final["passed"] and tested["kind"] == "pass" and
            re.search(rf"^{case} .* \.\.\. ok$", tested["detail"], re.M)):
        raise RuntimeError("Lượt sau chưa đạt. Xem after.json hoặc lịch sử Rattel.")
    shutil.copyfile(workspace.parent / "after.json", workspace.parent / "pass.json")
    return first_id, last_id
