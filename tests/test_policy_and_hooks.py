import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ns_harness.policy import (  # noqa: E402
    ActiveScope,
    check_command,
    check_path_access,
    load_policy,
    match_glob,
)
from ns_harness.verifier import run_verification  # noqa: E402


class TestPolicyAndHooks(unittest.TestCase):
    def test_match_glob_handles_root_and_nested(self) -> None:
        self.assertTrue(match_glob(".env", "**/.env"))
        self.assertTrue(match_glob("services/api/.env", "**/.env"))
        self.assertTrue(match_glob("config/secrets/prod.json", "**/secrets/**"))
        self.assertFalse(match_glob("src/app.py", "**/.env"))

    def test_path_access_blocks_escape_env_and_scope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            policy = load_policy(ROOT)
            scope = ActiveScope(task="demo", allowed_paths=["src/**"])

            self.assertEqual(check_path_access("../outside.py", root, policy, scope, "write")[0], "deny")
            self.assertEqual(check_path_access(".env", root, policy, scope, "read")[0], "deny")
            self.assertEqual(check_path_access(".env.local", root, policy, scope, "write")[0], "deny")
            self.assertEqual(check_path_access(".agents/hooks.json", root, policy, scope, "write")[0], "ask")
            self.assertEqual(check_path_access("other.py", root, policy, scope, "write")[0], "deny")
            self.assertEqual(check_path_access("src/main.py", root, policy, scope, "write")[0], "allow")

    def test_command_guard_blocks_dangerous_commands(self) -> None:
        policy = load_policy(ROOT)
        self.assertEqual(check_command("git reset --hard HEAD~1", ROOT, policy)[0], "deny")
        self.assertEqual(check_command("cat .env", ROOT, policy)[0], "deny")
        self.assertEqual(check_command("rm -rf /", ROOT, policy)[0], "deny")
        self.assertEqual(check_command("python -m unittest", ROOT, policy)[0], "allow")

    def test_verifier_catches_dynamic_secret_pattern(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Construct fake secret dynamically so this test file stays clean.
            fake_key = "AIza" + "X" * 35
            (root / "leak.py").write_text(f"KEY = '{fake_key}'\n", encoding="utf-8")
            report = run_verification(root, run_tests=False)
            self.assertFalse(report.passed)
            sec_check = next(c for c in report.checks if c.name == "secrets_and_shortcuts")
            self.assertFalse(sec_check.passed)

    def test_hook_runner_pre_tool_and_stop_from_agents_cwd(self) -> None:
        script = ROOT / ".agents" / "scripts" / "hook_runner.py"
        deny_event = {
            "toolCall": {
                "name": "write_to_file",
                "args": {"TargetFile": str(ROOT / ".env")},
            }
        }
        proc_deny = subprocess.run(
            [sys.executable, str(script), "pre-tool"],
            cwd=str(ROOT / ".agents"),
            input=json.dumps(deny_event),
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=True,
        )
        out_deny = json.loads(proc_deny.stdout)
        self.assertEqual(out_deny["decision"], "deny")
        self.assertTrue(set(out_deny.keys()).issubset({"decision", "reason"}))

        allow_event = {
            "toolCall": {
                "name": "replace_file_content",
                "args": {"TargetFile": str(ROOT / "README.md")},
            }
        }
        proc_allow = subprocess.run(
            [sys.executable, str(script), "pre-tool"],
            cwd=str(ROOT / ".agents"),
            input=json.dumps(allow_event),
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=True,
        )
        self.assertEqual(json.loads(proc_allow.stdout)["decision"], "allow")

        stop_loop_guard = {"terminationReason": "NO_TOOL_CALL", "continuationActive": True}
        proc_stop = subprocess.run(
            [sys.executable, str(script), "stop"],
            cwd=str(ROOT / ".agents"),
            input=json.dumps(stop_loop_guard),
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=True,
        )
        self.assertEqual(json.loads(proc_stop.stdout), {"decision": "stop"})


if __name__ == "__main__":
    unittest.main()
