import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ns_harness.policy import load_policy  # noqa: E402
from ns_harness.router import LLMResponse  # noqa: E402
from ns_harness.test_gen import (  # noqa: E402
    _synthesize_js_with_carbon,
    generate_spec_tests,
    run_generated_js_tests,
)


def _write_spec(root: Path, task_id: str = "js_task") -> None:
    specs = root / "specs"
    specs.mkdir(exist_ok=True)
    (specs / f"{task_id}.json").write_text(
        json.dumps({
            "task_id": task_id,
            "workspace_root": str(root.resolve()),
            "allowed_paths": ["src/**"],
            "test_files": ["tests/**"],
            "forbidden_files": [".env"],
            "budget": {"carbon_calls": 1, "hydrogen_calls": 1},
            "requires": [],
            "ensures": [],
        }),
        encoding="utf-8",
    )


class TestGenJS(unittest.TestCase):
    def test_ast_mode_js_jest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "math.js").write_text("export function add(a, b) { return a + b; }\n", encoding="utf-8")
            _write_spec(root, "math_jest")
            rep = generate_spec_tests(
                spec_id="math_jest",
                workspace_root=root,
                mode="ast",
                language="js",
                framework="jest",
            )
            self.assertEqual(rep["mode"], "ast")
            self.assertEqual(rep["language"], "js")
            self.assertIn("describe(", rep["test_code"])
            self.assertIn("it(", rep["test_code"])
            self.assertIn("expect(", rep["test_code"])
            self.assertTrue((root / rep["test_file"]).is_file())

    def test_ast_mode_ts_vitest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "math.ts").write_text("export function add(a: number, b: number): number { return a + b; }\n", encoding="utf-8")
            _write_spec(root, "math_vitest")
            rep = generate_spec_tests(
                spec_id="math_vitest",
                workspace_root=root,
                mode="ast",
                language="ts",
                framework="vitest",
            )
            self.assertEqual(rep["mode"], "ast")
            self.assertIn('import { describe, it, expect } from "vitest";', rep["test_code"])

    def test_python_mode_regression(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
            _write_spec(root, "py_reg")
            rep = generate_spec_tests(spec_id="py_reg", workspace_root=root, mode="ast", language="python")
            self.assertEqual(rep["mode"], "ast")
            self.assertTrue(rep["test_file"].endswith(".py"))

    def test_synthesize_js_valid_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            backend = MagicMock()
            backend.generate.return_value = LLMResponse(
                text="```javascript\ndescribe('add', () => { it('adds', () => { expect(1 + 2).toBe(3); }); });\n```",
                tool_calls=[],
                input_tokens=10,
                output_tokens=20,
            )
            code, status = _synthesize_js_with_carbon(
                [{"file": "src/a.js", "function": "add", "params": [], "returns": "number"}],
                "jest",
                ["src/a.js"],
                backend,
                load_policy(root),
                suffix=".js",
            )
            self.assertEqual(status, "ok")
            self.assertIn("expect(1 + 2).toBe(3)", code)

    def test_synthesize_js_trivial_expect_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend = MagicMock()
            backend.generate.return_value = LLMResponse(
                text="it('fake', () => { expect(true).toBe(true); });",
                tool_calls=[],
                input_tokens=5,
                output_tokens=5,
            )
            _, status = _synthesize_js_with_carbon([], "jest", [], backend, load_policy(Path(tmp)), suffix=".js")
            self.assertEqual(status, "trivial_test")

    def test_synthesize_js_skip_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend = MagicMock()
            backend.generate.return_value = LLMResponse(
                text="test.skip('later', () => { expect(2).toBe(2); });",
                tool_calls=[],
                input_tokens=5,
                output_tokens=5,
            )
            _, status = _synthesize_js_with_carbon([], "jest", [], backend, load_policy(Path(tmp)), suffix=".js")
            self.assertEqual(status, "trivial_test")

    def test_synthesize_js_no_expect_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend = MagicMock()
            backend.generate.return_value = LLMResponse(
                text="it('empty', () => { const x = 1; });",
                tool_calls=[],
                input_tokens=5,
                output_tokens=5,
            )
            _, status = _synthesize_js_with_carbon([], "jest", [], backend, load_policy(Path(tmp)), suffix=".js")
            self.assertEqual(status, "trivial_test")

    def test_synthesize_js_llm_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend = MagicMock()
            backend.generate.side_effect = RuntimeError("API down")
            _, status = _synthesize_js_with_carbon([], "jest", [], backend, load_policy(Path(tmp)), suffix=".js")
            self.assertEqual(status, "llm_error")

    def test_synthesize_js_syntax_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            backend = MagicMock()
            backend.generate.return_value = LLMResponse(
                text="describe('bad', () => { it('oops', () => { expect(1).toBe(1; }); });",
                tool_calls=[],
                input_tokens=5,
                output_tokens=5,
            )
            _, status = _synthesize_js_with_carbon([], "jest", [], backend, load_policy(Path(tmp)), suffix=".js")
            self.assertEqual(status, "syntax_error")

    def test_run_generated_js_tests_parses_sse_test_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test_file = root / "__autotest__" / "sample.test.ts"
            test_file.parent.mkdir(parents=True)
            test_file.write_text("expect(1).toBe(1);\n", encoding="utf-8")

            sse_bytes = (
                b"event: started\ndata: {\"job_id\": \"j1\"}\n\n"
                b"event: done\ndata: {\"report\": {\"items\": [{\"scope\": \"command\", \"detail\": \"ok\", \"test_result\": {\"runner\": \"jest\", \"total\": 5, \"passed\": 5, \"parsed_ok\": true}}]}}\n\n"
            )
            fake_resp = MagicMock()
            fake_resp.__enter__.return_value = io.BytesIO(sse_bytes)
            fake_resp.__exit__.return_value = False
            with patch("urllib.request.urlopen", return_value=fake_resp):
                tr = run_generated_js_tests(workspace_root=root, test_file_rel="__autotest__/sample.test.ts")
            self.assertTrue(tr["parsed_ok"])
            self.assertEqual(tr["passed"], 5)

    def test_run_generated_js_tests_missing_test_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test_file = root / "__autotest__" / "sample.test.ts"
            test_file.parent.mkdir(parents=True)
            test_file.write_text("expect(1).toBe(1);\n", encoding="utf-8")

            sse_bytes = (
                b"event: done\ndata: {\"report\": {\"items\": [{\"scope\": \"command\", \"detail\": \"raw log\"}]}}\n\n"
            )
            fake_resp = MagicMock()
            fake_resp.__enter__.return_value = io.BytesIO(sse_bytes)
            fake_resp.__exit__.return_value = False
            with patch("urllib.request.urlopen", return_value=fake_resp):
                tr = run_generated_js_tests(workspace_root=root, test_file_rel="__autotest__/sample.test.ts")
            self.assertFalse(tr["parsed_ok"])
            self.assertEqual(tr["raw_tail"], "raw log")

    def test_run_generated_js_tests_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            test_file = root / "__autotest__" / "sample.test.ts"
            test_file.parent.mkdir(parents=True)
            test_file.write_text("expect(1).toBe(1);\n", encoding="utf-8")

            with patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
                tr = run_generated_js_tests(workspace_root=root, test_file_rel="__autotest__/sample.test.ts")
            self.assertFalse(tr["parsed_ok"])
            self.assertEqual(tr["reason"], "timeout")

    def test_generate_respects_jest_config_testmatch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "math.ts").write_text("export function add(a: number, b: number): number { return a + b; }\n", encoding="utf-8")
            (root / "jest.config.js").write_text(
                'module.exports = { testMatch: ["**/custom_tests/**/*.test.ts"] };\n',
                encoding="utf-8",
            )
            _write_spec(root, "cfg_task")
            rep = generate_spec_tests(spec_id="cfg_task", workspace_root=root, mode="ast", language="ts", framework="jest")
            self.assertTrue(rep["test_file"].startswith("custom_tests/"))
            self.assertTrue((root / rep["test_file"]).is_file())

    def test_generate_without_config_uses_dunder_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "math.ts").write_text("export function add(a: number, b: number): number { return a + b; }\n", encoding="utf-8")
            _write_spec(root, "default_task")
            rep = generate_spec_tests(spec_id="default_task", workspace_root=root, mode="ast", language="ts", framework="jest")
            self.assertTrue(rep["test_file"].startswith("__tests__/"))

    def test_generate_explicit_output_rel_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "math.ts").write_text("export function add(a: number, b: number): number { return a + b; }\n", encoding="utf-8")
            _write_spec(root, "explicit_task")
            rep = generate_spec_tests(
                spec_id="explicit_task",
                workspace_root=root,
                mode="ast",
                language="ts",
                framework="jest",
                output_rel="my_dir/custom.test.ts",
            )
            self.assertEqual(rep["test_file"], "my_dir/custom.test.ts")


if __name__ == "__main__":
    unittest.main()
