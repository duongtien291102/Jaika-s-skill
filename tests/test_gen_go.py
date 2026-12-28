import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ns_harness.test_gen import build_ast_test_code_go, extract_target_signatures, generate_spec_tests  # noqa: E402


class TestGenGo(unittest.TestCase):
    def test_extract_go_exported_functions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.go").write_text("package demo\nfunc Add(a, b int) int { return a + b }\nfunc hidden(x int) int { return x }\n", encoding="utf-8")
            (root / "b.go").write_text("package demo\nfunc Greet(name string) string { return name }\n", encoding="utf-8")
            (root / "c.go").write_text("package demo\nfunc IsPositive(n int) bool { return n > 0 }\n", encoding="utf-8")
            sigs = extract_target_signatures(root, ("*.go",), language="go")
            self.assertEqual({s["function"] for s in sigs}, {"Add", "Greet", "IsPositive"})

    def test_build_ast_test_code_go_syntax(self) -> None:
        code = build_ast_test_code_go(
            [{"function": "Add", "params": [{"name": "a", "type": "int"}, {"name": "b", "type": "int"}], "returns": "int"}],
            package_name="demo",
        )
        self.assertIn("package demo", code)
        self.assertIn('import "testing"', code)
        self.assertIn("func TestAuto_Add(t *testing.T)", code)

    def test_generate_spec_tests_go_writes_same_dir_and_locks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pkg").mkdir()
            (root / "pkg" / "math.go").write_text("package pkg\nfunc Double(x int) int { return x * 2 }\n", encoding="utf-8")
            specs = root / "specs"
            specs.mkdir()
            (specs / "go_task.json").write_text(
                json.dumps({
                    "task_id": "go_task",
                    "workspace_root": str(root.resolve()),
                    "allowed_paths": ["pkg/math.go"],
                    "test_files": ["pkg/existing_test.go"],
                    "forbidden_files": [".env"],
                    "budget": {"carbon_calls": 1, "hydrogen_calls": 1},
                    "requires": [],
                    "ensures": [],
                }),
                encoding="utf-8",
            )
            rep = generate_spec_tests(spec_id="go_task", workspace_root=root, mode="ast", language="go", lock_spec=True)
            self.assertEqual(rep["test_file"], "pkg/go_task_test.go")
            self.assertTrue((root / rep["test_file"]).is_file())
            self.assertTrue(rep["spec_locked"])


if __name__ == "__main__":
    unittest.main()
