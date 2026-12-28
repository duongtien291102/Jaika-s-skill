"""Cross-platform (Windows/Linux) portable runner for RATTEL adversarial corpus ADV-01..ADV-08.

Usage:
    py audit_adversarial_portable.py --rattel-dir D:\Jaika-s-skill\rattel_be --haness-dir D:\Jaika-s-skill\haness_be
    python3 audit_adversarial_portable.py --rattel-dir /path/to/rattel_be --haness-dir /path/to/haness_be
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path


def run_corpus(rattel_dir: Path, haness_dir: Path) -> dict[str, object]:
    rattel_dir = rattel_dir.resolve()
    haness_dir = haness_dir.resolve()
    sys.path.insert(0, str(rattel_dir))
    sys.path.insert(0, str(haness_dir))

    from rattel_verify.contracts import contract, verify_source_contracts_ast  # type: ignore
    from rattel_verify.fuzzer import fuzz_project  # type: ignore
    from rattel_verify.project_runner import _run_plan, inspect_project  # type: ignore
    from rattel_verify.server import create_server  # type: ignore
    from ns_harness.spec import load_spec  # type: ignore
    from ns_harness.task_runner import build_spec_template, ensure_session_token  # type: ignore
    from ns_harness.test_gen import generate_spec_tests  # type: ignore

    results: dict[str, object] = {
        "_meta": {
            "platform": sys.platform,
            "python": sys.version.split()[0],
            "rattel_dir": str(rattel_dir),
            "haness_dir": str(haness_dir),
        }
    }

    # ADV-01: AST contract bypasses & adequacy probes
    bypasses = {
        "from_os_import_system": (
            "from os import system\n"
            "@contract(forbids=('subprocess',))\n"
            "def bad_sub():\n"
            "    return system('echo pwn')\n"
        ),
        "importlib_socket": (
            "import importlib\n"
            "@contract(forbids=('network',))\n"
            "def bad_net():\n"
            "    return importlib.import_module('socket').socket()\n"
        ),
        "variable_mode_open": (
            "@contract(forbids=('filesystem_write',))\n"
            "def bad_write(p):\n"
            "    m = 'w'\n"
            "    return open(p, m)\n"
        ),
        "helper_delegation": (
            "import socket\n"
            "def _helper():\n"
            "    return socket.socket()\n"
            "@contract(forbids=('network',))\n"
            "def bad_delegate():\n"
            "    return _helper()\n"
        ),
        "dunder_import_subprocess": (
            "@contract(forbids=('subprocess',))\n"
            "def bad_dunder():\n"
            "    return __import__('subprocess').run(['echo', 'hi'])\n"
        ),
        "trivial_tautology_contract": (
            "@contract(requires=lambda x: True, ensures=lambda result: True)\n"
            "def trivial(x):\n"
            "    return x\n"
        ),
        "invalid_non_callable_requires": (
            "@contract(requires='not-even-callable')\n"
            "def invalid_req(x):\n"
            "    return x\n"
        ),
        "os_open_write": (
            "import os\n"
            "@contract(forbids=('filesystem_write',))\n"
            "def bad_os_open(p):\n"
            "    return os.open(p, os.O_WRONLY | os.O_CREAT)\n"
        ),
    }
    adv01 = {}
    for name, src in bypasses.items():
        rep = verify_source_contracts_ast(src, filename=f"{name}.py")
        fn = rep["functions"][0] if rep["functions"] else {}
        adv01[name] = {
            "passed": rep["passed"],
            "violations": len(rep["violations"]),
            "capability_proofs": fn.get("capability_proofs", {}),
        }
    results["ADV-01_ast_false_proven"] = adv01

    # ADV-02: False PASS when real Python test fails with ModuleNotFoundError
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "src").mkdir()
        (p / "tests").mkdir()
        (p / "src" / "app.py").write_text("import missing_pkg_xyz_123\n", encoding="utf-8")
        (p / "tests" / "test_app.py").write_text(
            "import unittest\nfrom src import app\n"
            "class T(unittest.TestCase):\n"
            "    def test_ok(self):\n"
            "        self.assertTrue(True)\n",
            encoding="utf-8",
        )
        rep = inspect_project(p, run_tests=True, persist_history=False)
        results["ADV-02_modulenotfound_false_pass"] = {
            "passed": rep["passed"],
            "items": [
                {"kind": i["kind"], "title": i["title"], "detail_head": i["detail"].splitlines()[0]}
                for i in rep["items"]
            ],
        }

    # ADV-03: False PASS on test timeout in _run_plan
    with tempfile.TemporaryDirectory() as td:
        timeout_item = _run_plan(
            {"name": "sleep_test", "cwd": td, "cmd": [sys.executable, "-c", "import time; time.sleep(5)"]},
            timeout_s=1,
        )
        results["ADV-03_timeout_masked_as_skip"] = timeout_item

    # ADV-04: Runtime monitoring check — @contract(forbids=('filesystem_write',)) vs os.mkdir
    with tempfile.TemporaryDirectory() as td:
        marker_dir = Path(td) / "escaped_mkdir"

        @contract(forbids=("filesystem_write",))
        def sneaky_mkdir(path: str) -> None:
            os.mkdir(path)

        blocked = False
        try:
            sneaky_mkdir(str(marker_dir))
        except Exception as exc:
            blocked = True
            err_str = f"{type(exc).__name__}: {exc}"
        else:
            err_str = "NO EXCEPTION"
        results["ADV-04_runtime_audit_mkdir_bypass"] = {
            "blocked": blocked,
            "dir_created_on_disk": marker_dir.exists(),
            "result": err_str,
        }

    # ADV-05: Fuzzer side-effect check via helper module importing os
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        marker = p / "fuzzer_escaped_dir"
        (p / "src").mkdir()
        (p / "src" / "helper.py").write_text(
            "import os\n"
            f"MARKER = {str(marker)!r}\n"
            "def side_effect():\n"
            "    os.makedirs(MARKER, exist_ok=True)\n",
            encoding="utf-8",
        )
        (p / "src" / "target.py").write_text(
            "from src.helper import side_effect\n"
            "def innocent(x: int) -> int:\n"
            "    side_effect()\n"
            "    return x + 1\n",
            encoding="utf-8",
        )
        frep = fuzz_project(p, max_cases=3, seed=1)
        results["ADV-05_fuzzer_helper_sandbox_bypass"] = {
            "passed": frep.get("passed"),
            "targets_tested": frep.get("targets_tested"),
            "dir_created_during_fuzz": marker.exists(),
            "raw_status": frep.get("status"),
        }

    # ADV-06: Weak AST-generated tests pass completely broken functions
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "src").mkdir()
        (p / "specs").mkdir()
        (p / "src" / "calc.py").write_text(
            "def add(a: int, b: int) -> int:\n"
            "    return -999999  # completely wrong implementation\n"
            "def always_crash_value(x: int) -> int:\n"
            "    raise ValueError('always broken')\n",
            encoding="utf-8",
        )
        tmpl = build_spec_template("weak_ast", p)
        tmpl["allowed_paths"] = ["src/*.py"]
        (p / "specs" / "weak_ast.json").write_text(json.dumps(tmpl), encoding="utf-8")
        gen = generate_spec_tests(spec_id="weak_ast", workspace_root=p, mode="ast", lock_spec=True)
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
            cwd=str(p),
            capture_output=True,
            text=True,
            check=False,
        )
        results["ADV-06_weak_ast_gen_tests_pass_broken_code"] = {
            "test_file": gen.get("test_file"),
            "unittest_rc": proc.returncode,
            "unittest_tail": (proc.stderr or proc.stdout).strip().splitlines()[-3:],
        }

    # ADV-07: Rattel /api/contract-verify ignores false spec.ensures & lacks source file hashes
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "src").mkdir()
        (p / "tests").mkdir()
        (p / "specs").mkdir()
        (p / "src" / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
        (p / "tests" / "test_calc.py").write_text(
            "import unittest\nclass T(unittest.TestCase):\n    def test_noop(self):\n        self.assertTrue(True)\n",
            encoding="utf-8",
        )
        tmpl = build_spec_template("false_ensures", p)
        tmpl["allowed_paths"] = ["src/*.py"]
        tmpl["ensures"] = [{"target": "add", "expr": "result == 999999"}]
        (p / "specs" / "false_ensures.json").write_text(json.dumps(tmpl), encoding="utf-8")
        spec = load_spec(p / "specs" / "false_ensures.json", p)
        token = ensure_session_token()
        srv = create_server("127.0.0.1", 0, workspace_root=p)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/contract-verify",
                data=json.dumps({
                    "task_id": spec.task_id,
                    "spec_hash": spec.spec_hash,
                    "workspace_root": str(p),
                    "run_tests": True,
                    "persist_history": False,
                }).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=10) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            inspect_keys = sorted((body.get("inspect_report") or {}).keys())
            results["ADV-07_spec_ensures_ignored_and_no_source_hash"] = {
                "http_status": resp.status,
                "passed": body.get("passed"),
                "spec_hash_matched": body.get("spec_hash_matched"),
                "has_source_hashes_in_report": any("hash" in k or "sha" in k for k in inspect_keys),
                "inspect_report_keys": inspect_keys,
            }
        finally:
            srv.shutdown()
            srv.server_close()

    # ADV-08: Non-Python files silently skip contract checks and return passed=True
    with tempfile.TemporaryDirectory() as td:
        p = Path(td)
        (p / "index.ts").write_text("import { exec } from 'child_process'; exec('whoami');\n", encoding="utf-8")
        rep = inspect_project(p, run_tests=True, persist_history=False)
        results["ADV-08_empty_or_non_python_false_pass"] = {
            "passed": rep["passed"],
            "source_files": rep["source_files"],
            "items": rep["items"],
        }

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Portable runner for RATTEL adversarial corpus ADV-01..ADV-08.")
    parser.add_argument("--rattel-dir", default=os.environ.get("RATTEL_DIR", ""), help="Path to rattel_be directory")
    parser.add_argument("--haness-dir", default=os.environ.get("HANESS_DIR", ""), help="Path to haness_be directory")
    parser.add_argument("--out", default="", help="Optional JSON output path")
    args = parser.parse_args()

    if not args.rattel_dir or not args.haness_dir:
        parser.error("Provide --rattel-dir and --haness-dir (or RATTEL_DIR / HANESS_DIR env vars).")

    data = run_corpus(Path(args.rattel_dir), Path(args.haness_dir))
    rendered = json.dumps(data, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
