import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rattel_verify.alpha.core import approval_pin, run
from rattel_verify.alpha.integration import CLAIMS, fixture_digest, request_json
from rattel_verify.alpha.schema import read_input, revision
from rattel_verify.project_runner import inventory_project
from rattel_verify.security import approve_ai_context, minimize


def write(root, file, value):
    plain = json.dumps(value).encode()
    (root / file).write_bytes(plain)
    return hashlib.sha256(plain).hexdigest()


def fixture(root, capability="http", variant="correct"):
    key = "inventory.reserve.idempotency"
    action = {"action": "reserve", "args": {"key": "A", "quantity": 1}}
    chain = [action, action]
    initial = {"available": 2, "reservations": {}}
    actor = "tenant-b" if capability == "authorization" else "operator"
    post = initial if actor == "tenant-b" else {"available": 1, "reservations": {"A": {"quantity": 1, "active": True}}}
    result = {"accepted": actor == "operator", "reservation": "A" if actor == "operator" else None}
    if capability == "authorization":
        result["status"] = 403
    if capability == "cross_service":
        result["reservation_keys"] = ["A"]
    reference = {"post": post, "result": result}
    mutant = {"post": dict(post, available=0), "result": result}
    oracle = {"schema_version": 2, "initial": initial, "actions": {"reserve": {"key": ["A"], "quantity": [1]}},
              "reference": {"reserve": ["literal", reference]},
              "invariants": [{"id": "stock", "rule": key, "scope": "cross-operation", "phase": "post", "guard": True,
                              "assertion": ["eq", ["ref", "post", "available"], post["available"]]}],
              "examples": [chain], "controls": [{"trace": chain, "expected": [reference, reference],
                          "mutant": [reference, mutant], "assertion": "stock", "step": 2}],
              "min_generated": 1, "max_steps": 2,
              "bindings": {"actions": {"reserve": {"operation": "reserve", "actor": actor}}, "min_cases": 1}}
    osum = write(root, "sts.json", oracle)
    fsum = write(root, "fixture.json", {"version": 1, "fixture": "rattel-dms", "variant": variant,
                                        "implementation_sha256": fixture_digest()})
    spec_hash = write(root, "spec.json", {"rules": {key: {"1": {
        "fixture": "fixture.json", "oracle": "sts.json", "oracle_sha256": osum}}}})
    rule = dict(id=key, version=1, provenance="USER_CONFIRMED", approval={"state": "APPROVED", "by": "Synthetic control"},
                spec="spec.json", spec_hash=spec_hash, scope="Integration fixture only", assumptions=[], exceptions=[])
    rule["revision_hash"] = revision(rule)
    ob = dict(id="integration-test", rule=key, version=1, required=True, applicable=True, reason="Synthetic control",
              rule_revision=rule["revision_hash"], capability=capability, fixture="fixture.json", oracle="sts.json",
              budget={"seconds": 15}, dependencies=[])
    write(root, "registry.json", {"schema_version": 2, "mode": "synthetic", "rules": [rule], "obligations": [ob]})
    pin = approval_pin(rule, ob, {"spec.json": spec_hash, "fixture.json": fsum, "sts.json": osum})
    return {"RATTEL_TRUSTED_PROJECT": str(root), "RATTEL_BUSINESS_APPROVALS": pin}


class Privacy(unittest.TestCase):
    def test_files_rejected_before_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = [".env", "dump.bak", "prod.db", "app.sqlite", "secrets.py", "employees.csv"]
            for name in names:
                (root / name).write_text("CANARY_DUMP_03", encoding="utf-8")
            (root / "app.py").write_text("x = 1", encoding="utf-8")
            with patch("pathlib.Path.open", side_effect=AssertionError("unexpected read")):
                for name in names + ["../not-permitted.py"]:
                    with self.assertRaises(ValueError):
                        read_input(root, name)
                self.assertEqual(inventory_project(root)[0], ["app.py"])

    def test_privacy_export_and_ai_fail_closed(self):
        value = {"token": "CANARY_TOK_11", "detail": "CANARY_KEY_12 postgres://user:pass@db"}
        self.assertEqual(minimize(value), {"detail": "[REDACTED] [REDACTED DSN]"})
        with self.assertRaises(ValueError):
            approve_ai_context("finite synthetic context", mode="LOCAL_PRIVATE")
        with self.assertRaises(ValueError):
            approve_ai_context("CANARY_KEY_14", mode="AI_ASSISTED")
        with patch("rattel_verify.security.privacy_mode", side_effect=ValueError("guard unavailable")):
            self.assertEqual(run(Path.cwd(), "missing.json")["execution"], "BLOCKED")

    def test_invalid_request_and_unchanged_projection(self):
        from rattel_verify.alpha.integration_fixture import service
        import time
        initial = {"available": 2, "reservations": {}}
        with service(initial, "correct") as (port, identities):
            budget = [time.monotonic() + 2, 4]
            status, outcome = request_json(port, "reserve", identities["operator"], budget, {"key": "A"})
            self.assertEqual((status, outcome["accepted"]), (400, False))
            self.assertEqual(request_json(port, "state", identities["observer"], budget), (200, initial))

    def test_endpoint_blocked_before_socket_creation(self):
        with patch("rattel_verify.alpha.integration.HTTPConnection", side_effect=AssertionError("socket forbidden")):
            from rattel_verify.alpha.business import ChildFailure
            with self.assertRaises(ChildFailure) as exc:
                request_json(123, "https://outside.invalid", None, [0, 1])
            self.assertEqual(exc.exception.reason, "BLOCKED_ENDPOINT")


@unittest.skipUnless(os.name == "nt", "Requires Windows Job Objects")
class Integration(unittest.TestCase):
    def test_end_to_end_controls(self):
        cases = (("http", "correct", "PASS"), ("http", "duplicate_debit", "FAIL"),
                 ("data_integrity", "correct", "PASS"), ("authorization", "correct", "PASS"),
                 ("authorization", "authorization_bypass", "FAIL"),
                 ("cross_service", "correct", "PASS"), ("cross_service", "replica_mismatch", "FAIL"),
                 ("cross_service", "dependency_missing", "INCOMPLETE"),
                 ("http", "disclosure", "INCOMPLETE"))
        for capability, variant, expected in cases:
            with self.subTest(capability=capability, variant=variant), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                with patch.dict(os.environ, fixture(root, capability, variant)):
                    report = run(root, "registry.json", requested_privacy="SYNTHETIC_TEST")
                    self.assertEqual(report["gate"], expected, report)
                    row = report["rows"][0]
                    self.assertIn(CLAIMS[2], row["claims"])
                    if capability == "data_integrity":
                        self.assertIn(CLAIMS[1], row["claims"])
                    if variant == "duplicate_debit":
                        self.assertEqual(row["witness"]["step"], 2)
                        fresh = run(root, "registry.json", requested_privacy="SYNTHETIC_TEST", replay=row)
                        self.assertEqual(fresh["rows"][0]["replay"]["status"], "MATCH")
                    if variant == "dependency_missing":
                        self.assertEqual(row["reason"], "REQUIRED_SERVICE_UNAVAILABLE")
                    if variant == "disclosure":
                        self.assertEqual(row["reason"], "RESPONSE_DISCLOSURE")
                        self.assertNotIn("CANARY", json.dumps(report))

    def test_default_local_private_and_no_authorized_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.dict(os.environ, fixture(root)):
                report = run(root, "registry.json", requested_privacy="LOCAL_PRIVATE")
                self.assertEqual(report["rows"][0]["reason"], "PRIVACY_MODE_BLOCKED")
            with patch.dict(os.environ, dict(fixture(root), RATTEL_BUSINESS_APPROVALS="")):
                report = run(root, "registry.json", requested_privacy="SYNTHETIC_TEST")
                self.assertEqual(report["gate"], "NEEDS_REVIEW")
