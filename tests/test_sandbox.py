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


if __name__ == "__main__":
    unittest.main()
