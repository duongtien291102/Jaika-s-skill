"""Alpha 2 synthetic engine regression. No provider, external project, or data."""
import contextlib
import hashlib
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from rattel_verify.alpha import business
from rattel_verify.alpha.business_spec import plan
from rattel_verify.alpha.core import approval_pin, gate, run
from rattel_verify.alpha.schema import revision
from rattel_verify.server import create_server


def write(root, filename, value):
    raw = json.dumps(value).encode()
    (root / filename).write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def fixture(root, *, mutant=False, capability="pbt", guard=True, invalid_model=False):
    source = (
        'def transition(state, action, args):\n'
        '    print("ordinary diagnostic output")\n'
        '    count = state["n"] + args["delta"]\n'
        + ('    if args["delta"] == 2: count = -1\n' if mutant else '')
        + '    return {"post": {"n": count}, "result": count}\n'
    )
    data = source.encode()
    (root / "subject.py").write_bytes(data)
    fixture_hash = hashlib.sha256(data).hexdigest()
    key = "counter.nonnegative"
    case = [{"action": "add", "args": {"delta": 1}}]
    formula = ["add", ["ref", "pre", "n"], ["ref", "args", "delta"]]
    stspec = {
        "schema_version": 1, "initial": {"n": 0}, "actions": {"add": {"delta": [0, 1, 2, 3]}},
        "reference": {"add": {"post": {"n": formula}, "result": formula}},
        "invariants": [{"id": "check-n", "rule": key, "scope": "object", "phase": "post",
                        "guard": guard, "assertion": ["le", 0, ["ref", "post", "n"]]}],
        "examples": [case],
        "controls": [{"trace": case, "step": 1, "assertion": "check-n" if guard else "reference",
                      "expected": [{"post": {"n": 100 if invalid_model else 1}, "result": 1}],
                      "mutant": [{"post": {"n": -1}, "result": -1}]}],
        "min_generated": 2, "max_steps": 1 if capability == "pbt" else 4,
    }
    oracle_hash = write(root, "oracle.json", stspec)
    spec_hash = write(root, "spec.json", {"rules": {key: {"1": {
        "fixture": "subject.py", "oracle": "oracle.json", "oracle_sha256": oracle_hash}}}})
    rule = {"id": key, "version": 1, "approval": {"state": "APPROVED", "by": "Synthetic test reviewer"},
            "provenance": "USER_CONFIRMED", "spec": "spec.json", "spec_hash": spec_hash, "scope": "Fixture",
            "assumptions": [], "exceptions": []}
    rule["revision_hash"] = revision(rule)
    ob = {"id": "count-check", "rule": key, "version": 1, "rule_revision": rule["revision_hash"],
          "required": True, "applicable": True, "reason": "Synthetic test",
          "capability": capability, "fixture": "subject.py", "oracle": "oracle.json",
          "budget": {"seconds": 10}, "dependencies": []}
    registry = {"schema_version": 2, "mode": "synthetic", "rules": [rule], "obligations": [ob]}
    write(root, "registry.json", registry)
    pin = approval_pin(rule, ob, {"subject.py": fixture_hash, "spec.json": spec_hash, "oracle.json": oracle_hash})
    return {"RATTEL_TRUSTED_PROJECT": str(root), "RATTEL_BUSINESS_APPROVALS": pin,
            "RATTEL_BUSINESS_FIXTURES": fixture_hash}


@unittest.skipUnless(os.name == "nt", "Business workers require Windows Job Objects")
class BusinessEngine(unittest.TestCase):
    def test_authority_and_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = fixture(root)
            with patch.dict(os.environ, dict(env, RATTEL_BUSINESS_APPROVALS="")):
                pending = run(root, "registry.json")
            self.assertEqual(pending["gate"], "NEEDS_REVIEW")
            self.assertEqual(pending["rows"][0]["execution"], "NOT_RUN")
            with patch.dict(os.environ, env):
                self.assertEqual(run(root, "registry.json")["gate"], "PASS")
            env = fixture(root, mutant=True, capability="discovery")
            with patch.dict(os.environ, dict(env, RATTEL_BUSINESS_APPROVALS="")):
                observed = run(root, "registry.json")
            self.assertEqual(observed["rows"][0]["evidence_type"], "OBSERVED_TEST")
            self.assertEqual(observed["gate"], "NEEDS_REVIEW")

    def test_unmet_guard_and_oracle_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.dict(os.environ, fixture(root, guard=False)):
                report = run(root, "registry.json")
                self.assertEqual(report["gate"], "INCOMPLETE")
                self.assertEqual(report["rows"][0]["reason"], "COVERAGE_FLOOR_NOT_MET")
            with patch.dict(os.environ, fixture(root, invalid_model=True)):
                report = run(root, "registry.json")
                self.assertEqual(report["gate"], "NEEDS_REVIEW")
                self.assertEqual(report["rows"][0]["reason"], "ORACLE_CONTROLS_FAILED")

    def test_real_business_child_failure_and_timeout(self):
        for statement, status in (("raise MemoryError()", "RESOURCE_LIMIT"),
                                  ("import time; time.sleep(10)", "TIMEOUT")):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                env = fixture(root)
                path = root / "subject.py"
                path.write_text("def transition(state, action, args):\n    " + statement + "\n", encoding="utf-8")
                registry = json.loads((root / "registry.json").read_bytes())
                registry["obligations"][0]["budget"]["seconds"] = 2 if status == "TIMEOUT" else 10
                write(root, "registry.json", registry)
                env["RATTEL_BUSINESS_APPROVALS"] = approval_pin(registry["rules"][0], registry["obligations"][0], {
                    n: hashlib.sha256((root / n).read_bytes()).hexdigest()
                    for n in ("subject.py", "oracle.json", "spec.json")
                })
                with patch.dict(os.environ, env):
                    report = run(root, "registry.json")
                self.assertEqual(report["gate"], "INCOMPLETE", report)
                self.assertEqual(report["rows"][0]["execution"], status, report)
                self.assertTrue(report["rows"][0]["resources"]["job_limit_applied"])

    def test_stream_cancellation_of_business_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = fixture(root)
            marker = root / "ready"
            (root / "subject.py").write_text(
                "def transition(state, action, args):\n import pathlib, time\n"
                f" pathlib.Path({str(marker)!r}).touch()\n time.sleep(15)\n", encoding="utf-8")
            registry = json.loads((root / "registry.json").read_bytes())
            env["RATTEL_BUSINESS_APPROVALS"] = approval_pin(registry["rules"][0], registry["obligations"][0], {
                n: hashlib.sha256((root / n).read_bytes()).hexdigest()
                for n in ("subject.py", "oracle.json", "spec.json")
            })
            server = create_server("127.0.0.1", 0, root)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            headers = {"Content-Type": "application/json", "X-Requested-With": "fetch"}
            try:
                with patch.dict(os.environ, env), contextlib.closing(
                    http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=15)
                ) as conn:
                    conn.request("POST", "/api/v3/verify-stream", json.dumps(
                        {"folder": tmp, "registry": "registry.json"}), headers)
                    response = conn.getresponse()
                    self.assertEqual(response.readline().strip(), b"event: job")
                    job = json.loads(response.readline()[6:])
                    import time
                    deadline = time.monotonic() + 6
                    while not marker.exists() and time.monotonic() < deadline:
                        time.sleep(.04)
                    self.assertTrue(marker.exists())
                    with contextlib.closing(http.client.HTTPConnection(
                            "127.0.0.1", server.server_port, timeout=5)) as control:
                        control.request("POST", "/api/cancel", json.dumps(job), headers)
                        self.assertTrue(json.loads(control.getresponse().read())["cancelled"])
                    raw = response.read().decode()
                    frame = next(x for x in raw.split("\n\n") if x.startswith("event: done\n"))
                    report = json.loads(frame.split("data: ", 1)[1])
                    self.assertEqual(report["rows"][0]["execution"], "CANCELLED", report)
                    self.assertEqual(report["gate"], "INCOMPLETE")
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    def test_generated_mutant_and_cross_run_parity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.dict(os.environ, fixture(root, mutant=True, capability="stateful")):
                report = run(root, "registry.json", seed=55)
                self.assertEqual(report["gate"], "FAIL", report)
                row = report["rows"][0]
                self.assertEqual(row["witness"]["assertion"], "check-n")
                self.assertEqual(row["witness"]["trace"], [{"action": "add", "args": {"delta": 2}}])
                # Persist evidence outside inputs and run the normal CLI in a new process.
                output = root.parent / (root.name + "-row.json")
                try:
                    output.write_text(json.dumps(row), encoding="utf-8")
                    args = [sys.executable, "-m", "rattel_verify", "verify-v3", tmp, "--registry", "registry.json"]
                    cli = subprocess.run([*args, "--replay", str(output)], capture_output=True, check=True)
                    self.assertEqual(json.loads(cli.stdout)["rows"][0]["replay"]["status"], "MATCH")
                finally:
                    output.unlink(missing_ok=True)
                server = create_server("127.0.0.1", 0, root)
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    for suffix in ("", "-stream"):
                        with contextlib.closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=25)) as c:
                            c.request("POST", "/api/v3/verify" + suffix, json.dumps(
                                {"folder": tmp, "registry": "registry.json", "seed": 55}),
                                {"Content-Type": "application/json", "X-Requested-With": "fetch"})
                            response = c.getresponse()
                            self.assertEqual(response.status, 200)
                            raw = response.read().decode()
                            if suffix:
                                raw = next(x for x in raw.split("\n\n") if x.startswith("event: done\n")).split("data: ", 1)[1]
                            result = json.loads(raw)
                            self.assertEqual(result["gate"], "FAIL")
                            self.assertEqual(result["context_fingerprint"], report["context_fingerprint"])
                finally:
                    server.shutdown()
                    server.server_close()
                    thread.join()
                (root / "subject.py").write_text("# edited", encoding="utf-8")
                stale = run(root, "registry.json", replay=row)
                self.assertEqual(stale["execution"], "STALE")


class BusinessPolicy(unittest.TestCase):
    def test_optional_and_expression_safety(self):
        self.assertEqual(gate([{"applicable": True, "required": False, "oracle_approved": True, "execution": "COMPLETE"}]),
                         "NOT_EVALUATED")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fixture(root)
            spec = json.loads((root / "oracle.json").read_bytes())
            spec["invariants"][0]["assertion"] = ["import", "os"]
            with self.assertRaisesRegex(ValueError, "Unsupported expression"):
                plan(spec, "counter.nonnegative")

    def test_scenario_templates_validate_data_not_verdicts(self):
        from rattel_verify.alpha.scenarios import SCENARIOS, expand
        action = {"action": "a", "args": {}}
        domains = {"a": {}}
        cases = [{"kind": key, "trace": [action] * steps} for key, steps in SCENARIOS.items()]
        self.assertEqual(len(expand(cases, domains, 2)), 8)
        with self.assertRaises(ValueError):
            expand([{"kind": "retry", "trace": [action], "verdict": "VERIFIED"}], domains, 2)

    def test_unconfirmed_replay_preserves_finding(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fixture(root)
            request = {"root": td, "fixture": "subject.py", "oracle": "oracle.json", "capability": "pbt",
                       "fixture_sha256": hashlib.sha256((root / "subject.py").read_bytes()).hexdigest(),
                       "oracle_sha256": hashlib.sha256((root / "oracle.json").read_bytes()).hexdigest(),
                       "seed": 42, "deep": False, "rule_id": "counter.nonnegative", "seconds": 8}
            mock_target = iter([lambda state, case: [{"post": {"n": -1}, "result": -1}],
                                lambda state, case: business.reference(json.loads((root / "oracle.json").read_bytes()), case)])

            @contextlib.contextmanager
            def target(*args):
                yield next(mock_target)

            with patch.object(business, "target", target):
                row = business.run(request)
            self.assertEqual(row["execution"], "INCOMPLETE_REPLAY")
            self.assertEqual(row["type"], "UNCONFIRMED_FINDING")
            self.assertIn("trace", row["witness"])
