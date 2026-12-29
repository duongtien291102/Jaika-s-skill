from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from ns_harness.business_verification import business_passed, load_manifest, validate_manifest
from ns_harness.integrity import compare_snapshots, take_snapshot
from ns_harness.policy import ActiveScope


class Alpha2Consumer(unittest.TestCase):
    def test_gate_does_not_promote_incomplete_or_legacy(self):
        row = {"required": True, "applicable": True, "valid": True, "oracle_approved": True,
               "execution": "COMPLETE", "verdict": "VERIFIED", "capability": "pbt",
               "evidence_type": "BOUNDED_TEST"}
        report = {"gate": "PASS", "stale": False, "rows": [row]}
        self.assertTrue(business_passed(report))
        for gate in ("INCOMPLETE", "NOT_EVALUATED", "NEEDS_REVIEW", "FAIL"):
            self.assertFalse(business_passed(dict(report, gate=gate, passed=True)))
        for status in ("TIMEOUT", "CANCELLED", "RESOURCE_LIMIT", "ERROR"):
            self.assertFalse(business_passed(dict(report, rows=[dict(row, execution=status)])))
        self.assertFalse(business_passed(dict(report, rows=[])))
        self.assertFalse(business_passed(dict(report, rows=[dict(row, evidence_type="OBSERVED_TEST")])))
        self.assertFalse(business_passed({"passed": True}))

    def test_protected_oracle_change_and_rename(self):
        with tempfile.TemporaryDirectory() as td:
            parent = Path(td)
            root = parent / "work"
            root.mkdir()
            (root / "registry.json").write_text(json.dumps({"schema_version": 2,
                "rules": [{"spec": "spec.json"}], "obligations": [{"oracle": "expected.json"}]}))
            (root / "spec.json").write_text("{}")
            (root / "expected.json").write_text("{}")
            (root / "test.py").write_text("assert True")
            (root / "app.py").write_text("pass")
            before = take_snapshot(root)
            manifest = parent / "manifest.json"
            protected = {k: v for k, v in before.items() if k != "app.py"}
            manifest.write_text(json.dumps({"version": 1, "registry": "registry.json", "files": protected}))
            registry, paths = load_manifest(manifest, root)
            self.assertIn("expected.json", validate_manifest(root, registry, paths, before))
            (root / "expected.json").rename(root / "almost-expected.json")
            (root / "test.py").write_text("pass")
            after = take_snapshot(root)
            with self.assertRaisesRegex(ValueError, "changed"):
                validate_manifest(root, registry, paths, after)
            scope = ActiveScope(task="pilot", allowed_paths=["**"], test_files=list(paths))
            integrity = compare_snapshots(before, after, scope)
            self.assertFalse(integrity.passed)
            self.assertEqual(integrity.test_files_changed, ["expected.json", "test.py"])
