"""Unit tests for Harness Auto-Test Generator (0-token AST + compact Carbon mode) & Spec Lock."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from ns_harness.policy import load_active_scope
from ns_harness.router import LLMResponse
from ns_harness.server import create_server
from ns_harness.spec import load_spec
from ns_harness.task_runner import build_spec_template
from ns_harness.test_gen import generate_spec_tests


class _MockCarbonTestBackend:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def generate(
        self,
        *,
        role: str,
        model: str,
        thinking: str,
        system_prompt: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> LLMResponse:
        self.prompts.append(str(messages[-1]["content"]))
        code = (
            "```python\n"
            "import unittest\n"
            "from src.calc import safe_div\n\n"
            "class TestCarbonSafeDiv(unittest.TestCase):\n"
            "    def test_happy(self):\n"
            "        self.assertEqual(safe_div(10, 2), 5.0)\n"
            "    def test_zero(self):\n"
            "        with self.assertRaises(ValueError):\n"
            "            safe_div(10, 0)\n"
            "```\n"
        )
        return LLMResponse(text=code, input_tokens=95, output_tokens=70)


class _FailingBackend:
    def generate(self, **kwargs) -> LLMResponse:
        raise RuntimeError("API key missing")


class TestAutoTestGenerator(unittest.TestCase):
    def _make_workspace(self, root: Path, task_id: str = "calc_task") -> None:
        (root / "src").mkdir(parents=True, exist_ok=True)
        (root / "specs").mkdir(parents=True, exist_ok=True)
        (root / "src" / "calc.py").write_text(
            "def safe_div(a: int, b: int) -> float:\n"
            "    '''Divide a by b safely.'''\n"
            "    if b == 0:\n"
            "        raise ValueError('zero division')\n"
            "    return a / b\n",
            encoding="utf-8",
        )
        tmpl = build_spec_template(task_id, root)
        tmpl["allowed_paths"] = ["src/*.py"]
        (root / "specs" / f"{task_id}.json").write_text(json.dumps(tmpl, indent=2), encoding="utf-8")

    def test_ast_mode_zero_tokens_runnable_and_locks_spec(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_workspace(root, "calc_ast")
            res = generate_spec_tests(
                spec_id="calc_ast",
                workspace_root=root,
                mode="ast",
                prompt="Test safe_div edge cases",
                lock_spec=True,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["mode"], "ast")
            self.assertEqual(res["tokens_used"]["carbon_total_tokens"], 0)
            self.assertEqual(res["test_file"], "tests/test_gen_calc_ast.py")
            self.assertIn("src.calc.safe_div", res["functions_covered"])
            self.assertTrue(res["spec_locked"])

            # Generated unittest file actually runs and passes!
            proc = subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

            # Spec now locks generated test file in test_files & forbidden_files, and scope is spec_locked.
            updated = load_spec(root / "specs" / "calc_ast.json", root)
            self.assertIn("tests/test_gen_calc_ast.py", updated.test_files)
            self.assertIn("tests/test_gen_calc_ast.py", updated.forbidden_files)
            scope = load_active_scope(root)
            self.assertIsNotNone(scope)
            assert scope is not None
            self.assertTrue(scope.spec_locked)

    def test_carbon_mode_compact_prompt_and_runs_tests(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_workspace(root, "calc_carbon")
            mock_backend = _MockCarbonTestBackend()
            res = generate_spec_tests(
                spec_id="calc_carbon",
                workspace_root=root,
                mode="carbon",
                prompt="Verify safe_div raises ValueError on zero",
                lock_spec=True,
                backend=mock_backend,
            )
            self.assertEqual(res["mode"], "carbon")
            self.assertEqual(res["tokens_used"]["carbon_total_tokens"], 165)
            # Compact prompt only sends signature, NOT raw function body!
            self.assertIn("src.calc.safe_div(a: int, b: int) -> float", mock_backend.prompts[0])
            self.assertNotIn("raise ValueError('zero division')", mock_backend.prompts[0])

            proc = subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                cwd=str(root),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)

    def test_carbon_mode_graceful_fallback_to_ast(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_workspace(root, "calc_fb")
            res = generate_spec_tests(
                spec_id="calc_fb",
                workspace_root=root,
                mode="carbon",
                backend=_FailingBackend(),
                lock_spec=True,
            )
            self.assertEqual(res["mode"], "ast_fallback")
            self.assertEqual(res["tokens_used"]["carbon_total_tokens"], 0)
            self.assertIn("fell back to 0-token AST", res["warning"])

    def test_api_gen_tests_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._make_workspace(root, "calc_api")
            server = create_server("127.0.0.1", 0, workspace_root=root)
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/gen-tests",
                    data=json.dumps({"spec_id": "calc_api", "mode": "ast", "lock_spec": True}).encode("utf-8"),
                    headers={"Content-Type": "application/json", "X-Requested-With": "fetch"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=10) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(resp.status, 200)
                self.assertTrue(body["ok"])
                self.assertEqual(body["test_file"], "tests/test_gen_calc_api.py")
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
