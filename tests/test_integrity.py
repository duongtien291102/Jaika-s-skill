import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ns_harness.integrity import compare_snapshots, take_snapshot  # noqa: E402
from ns_harness.policy import ActiveScope  # noqa: E402


class TestIntegritySnapshot(unittest.TestCase):
    def test_snapshot_detects_change_and_ignores_noise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "src").mkdir()
            (root / "tests").mkdir()
            (root / "node_modules").mkdir()
            (root / "src" / "app.py").write_text("x = 1\n", encoding="utf-8")
            (root / "tests" / "test_app.py").write_text("assert True\n", encoding="utf-8")
            (root / "node_modules" / "ignored.js").write_text("var a = 1;\n", encoding="utf-8")

            before = take_snapshot(root)
            self.assertIn("src/app.py", before)
            self.assertIn("tests/test_app.py", before)
            self.assertNotIn("node_modules/ignored.js", before)

            # Allowed edit passes
            (root / "src" / "app.py").write_text("x = 2\n", encoding="utf-8")
            scope = ActiveScope(
                task="demo",
                allowed_paths=["src/**"],
                test_files=["tests/**"],
                forbidden_files=[".env"],
                spec_locked=True,
            )
            after_ok = take_snapshot(root)
            rep_ok = compare_snapshots(before, after_ok, scope)
            self.assertTrue(rep_ok.passed)
            self.assertEqual(rep_ok.modified, ["src/app.py"])

            # Editing test file fails integrity
            (root / "tests" / "test_app.py").write_text("assert False\n", encoding="utf-8")
            after_bad = take_snapshot(root)
            rep_bad = compare_snapshots(before, after_bad, scope)
            self.assertFalse(rep_bad.passed)
            self.assertEqual(rep_bad.test_files_changed, ["tests/test_app.py"])

    def test_snapshot_caps_enforced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                take_snapshot(root)

            (root / "a.txt").write_text("12345", encoding="utf-8")
            (root / "b.txt").write_text("67890", encoding="utf-8")
            with self.assertRaises(ValueError):
                take_snapshot(root, max_files=1)
            with self.assertRaises(ValueError):
                take_snapshot(root, max_bytes=4)


if __name__ == "__main__":
    unittest.main()
