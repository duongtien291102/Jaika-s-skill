import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ns_harness.spec import (  # noqa: E402
    SpecValidationError,
    compute_canonical_hash,
    load_spec,
    validate_expr_ast,
)


def _write_spec(ws: Path, data: dict) -> Path:
    spec_dir = ws / "specs"
    spec_dir.mkdir(parents=True, exist_ok=True)
    path = spec_dir / f"{data['task_id']}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class TestTaskSpec(unittest.TestCase):
    def test_valid_spec_and_canonical_hash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / "src").mkdir()
            (ws / "src" / "wallet.py").write_text(
                "def calc_advance(amount, balance):\n    return balance - amount\n",
                encoding="utf-8",
            )
            data_a = {
                "task_id": "feat-wallet",
                "workspace_root": str(ws),
                "allowed_paths": ["src/**"],
                "test_files": ["tests/**"],
                "forbidden_files": [".env"],
                "budget": {"carbon_calls": 1, "hydrogen_calls": 4},
                "requires": [{"target": "calc_advance", "expr": "amount > 0 and amount <= balance"}],
                "ensures": [{"target": "calc_advance", "expr": "result >= 0"}],
                "invariants": [{"expr": "balance never negative"}],
            }
            data_b = dict(reversed(list(data_a.items())))
            self.assertEqual(compute_canonical_hash(data_a), compute_canonical_hash(data_b))

            spec_path = _write_spec(ws, data_a)
            spec = load_spec(spec_path, ws)
            self.assertEqual(spec.task_id, "feat-wallet")
            self.assertEqual(spec.spec_hash, compute_canonical_hash(data_b))
            self.assertEqual(len(spec.warnings), 1)
            self.assertIn("invariants", spec.warnings[0])

    def test_rejects_mismatched_workspace_and_overlapping_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as other:
            ws = Path(tmp)
            bad_ws = _write_spec(
                ws,
                {
                    "task_id": "bad-ws",
                    "workspace_root": other,
                    "allowed_paths": ["src/**"],
                    "test_files": ["tests/**"],
                    "forbidden_files": [".env"],
                },
            )
            with self.assertRaises(SpecValidationError):
                load_spec(bad_ws, ws)

            overlap = _write_spec(
                ws,
                {
                    "task_id": "bad-overlap",
                    "workspace_root": str(ws),
                    "allowed_paths": ["**/*"],
                    "test_files": ["tests/**"],
                    "forbidden_files": [".env"],
                },
            )
            with self.assertRaises(SpecValidationError):
                load_spec(overlap, ws)

            dotdot = _write_spec(
                ws,
                {
                    "task_id": "bad-dotdot",
                    "workspace_root": str(ws),
                    "allowed_paths": ["src/../tests/**"],
                    "test_files": ["tests/**"],
                    "forbidden_files": [".env"],
                },
            )
            with self.assertRaises(SpecValidationError):
                load_spec(dotdot, ws)

    def test_ast_allowlist_and_name_validation(self) -> None:
        validate_expr_ast("amount > 0 and amount <= balance", allowed_names={"amount", "balance"})
        validate_expr_ast("result >= 0", allowed_names={"amount"})

        for bad_expr in (
            "2 ** 999999",
            "__import__('os')",
            "len(items)",
            "x.__class__",
            "(lambda a: a)(1)",
            "[i for i in items]",
            "f'{amount}'",
            "(x := 1)",
            "b'raw'",
            "5j",
            "x[1:2]",
            "x[*y]",
            "{1, 2}",
        ):
            with self.assertRaises(SpecValidationError, msg=bad_expr):
                validate_expr_ast(bad_expr, allowed_names={"amount", "items", "x", "y"})

        # Verify task_id path traversal rejected
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            evil = ws / "specs" / "evil.json"
            evil.parent.mkdir(parents=True, exist_ok=True)
            evil.write_text(
                json.dumps(
                    {
                        "task_id": "../evil",
                        "workspace_root": str(ws),
                        "allowed_paths": ["src/**"],
                        "test_files": ["tests/**"],
                        "forbidden_files": [".env"],
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(SpecValidationError):
                load_spec(evil, ws)

        with self.assertRaises(SpecValidationError):
            validate_expr_ast("typo_var > 0", allowed_names={"amount", "balance"})


if __name__ == "__main__":
    unittest.main()
