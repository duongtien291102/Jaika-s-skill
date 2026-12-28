import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ns_harness.sandbox import CodingSandbox  # noqa: E402


class TestCodingSandbox(unittest.TestCase):
    def test_write_read_slice_and_surgical_replace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sb = CodingSandbox(Path(tmp))
            self.assertTrue(sb.write_file("app.py", "def add(a, b):\n    return a - b\n").startswith("OK:"))
            read_out = sb.read_file("app.py", start_line=1, end_line=2)
            self.assertIn("return a - b", read_out)

            rep = sb.replace_in_file("app.py", "return a - b", "return a + b")
            self.assertTrue(rep.startswith("OK:"))
            self.assertIn("return a + b", (Path(tmp) / "app.py").read_text(encoding="utf-8"))

    def test_blocks_env_and_dangerous_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text("SECRET=1\n", encoding="utf-8")
            sb = CodingSandbox(root)
            self.assertTrue(sb.read_file(".env").startswith("DENIED:"))
            self.assertTrue(sb.write_file(".env", "X=2").startswith("DENIED:"))
            self.assertTrue(sb.run_sandbox_command("git reset --hard HEAD").startswith("DENIED:"))

    def test_tool_schemas_include_negative_space(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sb = CodingSandbox(Path(tmp))
            for tool in sb.tool_schemas():
                self.assertIn("do not", tool["description"].lower())

    def test_spec_lock_blocks_test_files_and_forbidden_files(self) -> None:
        from ns_harness.policy import ActiveScope, save_active_scope

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "tests").mkdir()
            (root / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
            (root / "tests" / "test_app.py").write_text("assert True\n", encoding="utf-8")
            save_active_scope(
                root,
                ActiveScope(
                    task="spec-lock-demo",
                    allowed_paths=["src/**"],
                    test_files=["tests/**"],
                    forbidden_files=[".env", "secrets/**"],
                    spec_hash="a" * 64,
                    spec_locked=True,
                ),
            )
            sb = CodingSandbox(root)
            self.assertTrue(sb.replace_in_file("src/app.py", "x = 1", "x = 2").startswith("OK:"))
            self.assertTrue(sb.replace_in_file("tests/test_app.py", "assert True", "assert False").startswith("DENIED:"))
            self.assertTrue(sb.write_file("tests/test_new.py", "pass\n").startswith("DENIED:"))
            self.assertTrue(sb.write_file("secrets/token.txt", "abc").startswith("DENIED:"))
            self.assertTrue(sb.write_file("../escape.py", "bad").startswith("DENIED:"))

    def test_overlap_still_blocked_by_sandbox(self) -> None:
        """When allowed_paths overlaps test_files (e.g. Go/C# same folder), runtime guard MUST refuse test edits."""
        from ns_harness.policy import ActiveScope, save_active_scope

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "src" / "math.go").write_text("package src\nfunc Add(a, b int) int { return a + b }\n", encoding="utf-8")
            (root / "src" / "math_test.go").write_text("package src\n// original test\n", encoding="utf-8")
            save_active_scope(
                root,
                ActiveScope(
                    task="go-overlap-guard",
                    allowed_paths=["src/*.go"],
                    test_files=["src/math_test.go"],
                    forbidden_files=[".env"],
                    spec_hash="b" * 64,
                    spec_locked=True,
                ),
            )
            sb = CodingSandbox(root)
            # CRITICAL: test_files checked BEFORE allowed_paths -> DENIED
            res_edit = sb.replace_in_file("src/math_test.go", "// original test", "// hacked")
            self.assertTrue(res_edit.startswith("DENIED:"))
            self.assertIn("test_files", res_edit)
            res_write = sb.write_file("src/math_test.go", "// overwritten\n")
            self.assertTrue(res_write.startswith("DENIED:"))
            self.assertIn("test_files", res_write)
            self.assertEqual((root / "src" / "math_test.go").read_text(encoding="utf-8"), "package src\n// original test\n")
            # Sanity: non-test file in same directory is still allowed
            self.assertTrue(sb.replace_in_file("src/math.go", "a + b", "a + b + 0").startswith("OK:"))


if __name__ == "__main__":
    unittest.main()
