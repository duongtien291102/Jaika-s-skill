import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ns_harness.task_runner import EXIT_PASSED, run_task  # noqa: E402


class TestHarnessCLI(unittest.TestCase):
    def _cli(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "ns_harness", *args],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )

    def test_init_spec_list_and_run_task_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "src").mkdir()
            (ws / "src" / "app.py").write_text("def ok():\n    return 1\n", encoding="utf-8")

            # 1. init-spec
            p_init = self._cli("init-spec", "--workspace", str(ws), "--task-id", "cli-demo")
            self.assertEqual(p_init.returncode, 0, p_init.stderr)
            self.assertTrue((ws / "specs" / "cli-demo.json").is_file())

            # 2. --list-specs
            p_list = self._cli("run-task", "--list-specs", "--workspace", str(ws))
            self.assertEqual(p_list.returncode, 0, p_list.stderr)
            listing = json.loads(p_list.stdout)
            self.assertEqual(len(listing["specs"]), 1)
            self.assertEqual(listing["specs"][0]["task_id"], "cli-demo")
            self.assertTrue(listing["specs"][0]["valid"])

            # 3. run-task --demo --no-rattel --format jsonl
            p_run = self._cli(
                "run-task",
                "--spec", "cli-demo",
                "--workspace", str(ws),
                "--demo",
                "--no-rattel",
                "--format", "jsonl",
            )
            self.assertEqual(p_run.returncode, 0, p_run.stderr)
            events = [json.loads(line)["event"] for line in p_run.stdout.splitlines() if line.strip()]
            self.assertIn("spec_loaded", events)
            self.assertIn("snapshot_before", events)
            self.assertIn("carbon_planned", events)
            self.assertIn("integrity_checked", events)
            self.assertIn("done", events)

    def test_run_task_on_event_callback_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "src").mkdir()
            (ws / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
            (ws / "specs").mkdir()
            (ws / "specs" / "ev-test.json").write_text(
                json.dumps(
                    {
                        "task_id": "ev-test",
                        "workspace_root": str(ws),
                        "allowed_paths": ["src/**"],
                        "test_files": ["tests/**"],
                        "forbidden_files": [".env"],
                    }
                ),
                encoding="utf-8",
            )
            seen: list[str] = []
            res = run_task(
                spec_id="ev-test",
                prompt="check events",
                workspace_root=ws,
                use_demo=True,
                call_rattel=False,
                on_event=lambda ev, _p: seen.append(ev),
            )
            self.assertEqual(res["exit_code"], EXIT_PASSED)
            self.assertEqual(
                seen,
                ["spec_loaded", "snapshot_before", "carbon_planned", "hydrogen_edit", "integrity_checked", "done"],
            )
            rp = res.get("report_path")
            if rp and Path(rp).exists():
                Path(rp).unlink()


if __name__ == "__main__":
    unittest.main()
