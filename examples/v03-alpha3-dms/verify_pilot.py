"""Reproduce the Alpha 3 controls from the approved Alpha 2 synthetic pilot."""
import argparse
import http.client
import threading
import json
import os
from pathlib import Path
import shutil
import tempfile
from unittest.mock import patch

from rattel_verify.alpha.core import approval_pin, run
from rattel_verify.alpha.integration import fixture_digest
from rattel_verify.alpha.schema import revision
from rattel_verify.server import create_server
from ns_harness.business_verification import business_passed, call_business_verify
from hashlib import sha256

ALPHA2 = Path(__file__).resolve().parents[1] / "v03-alpha-dms"


def read(path):
    return json.loads(path.read_bytes())


def write(path, value, *, exclusive=False):
    data = (json.dumps(value, indent=2, ensure_ascii=True) + "\n").encode()
    with path.open("xb" if exclusive else "wb") as stream:
        stream.write(data)
    return sha256(data).hexdigest()


def prepare(root, variant):
    root.mkdir()
    source = ALPHA2 / "fixture"
    previous = read(source / "registry.json")
    fsum = write(root / "fixture.json", {"version": 1, "fixture": "rattel-dms",
                                        "variant": variant, "implementation_sha256": fixture_digest()})
    index = {(r["id"], r["version"]): r for r in previous["rules"]}
    rules, obligations, pins = [], [], []
    for old in previous["obligations"]:
        original = index[old["rule"], old["version"]]
        sts = read(source / old["oracle"])
        sts["schema_version"] = 2
        sts["bindings"] = {"actions": {action: {"operation": action, "actor": "operator"}
                                       for action in sts["actions"]}, "min_cases": 1}
        osum = write(root / old["oracle"], sts)
        rule = dict(original, version=2)
        rule["spec_hash"] = write(root / rule["spec"], {
            "version": 2, "source_rule_revision": original["revision_hash"],
            "scope": "DMS Synthetic Pilot integration binding; business semantics inherited from approved revision",
            "rules": {rule["id"]: {"2": {"fixture": "fixture.json", "oracle": old["oracle"],
                                         "oracle_sha256": osum}}}
        })
        rule["revision_hash"] = revision(rule)
        rules.append(rule)
        for cap in ("http", "data_integrity"):
            ob = dict(old, id=old["id"] + "-" + cap, version=2, rule_revision=rule["revision_hash"],
                      fixture="fixture.json", capability=cap, budget={"seconds": 15})
            obligations.append(ob)
            pins.append(approval_pin(rule, ob, {"fixture.json": fsum, ob["oracle"]: osum,
                                               rule["spec"]: rule["spec_hash"]}))
    write(root / "registry.json", {"schema_version": 2, "mode": "synthetic", "rules": rules,
                                    "obligations": obligations})
    return ",".join(pins)


def verify(root, pins, privacy, replay=None):
    with patch.dict(os.environ, {"RATTEL_TRUSTED_PROJECT": str(root), "RATTEL_BUSINESS_APPROVALS": pins}):
        return run(root, "registry.json", requested_privacy=privacy, replay=replay)


def verify_consumers(root, approvals, reference, mutant_root, mutant_approvals, failure):
    reports = {}
    for target, pins, gate, captured in ((root, approvals, "PASS", reference),
                                         (mutant_root, mutant_approvals, "FAIL", failure)):
        with patch.dict(os.environ, {"RATTEL_TRUSTED_PROJECT": str(target), "RATTEL_BUSINESS_APPROVALS": pins,
                                    "RATTEL_PRIVACY_MODE": "SYNTHETIC_TEST"}):
            server = create_server("127.0.0.1", 0, target)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                report, error = call_business_verify(f"http://127.0.0.1:{server.server_port}", target,
                                                     "registry.json", captured["input_sha256"], 120)
                assert error is None and report["gate"] == gate and business_passed(report) == (gate == "PASS"), (
                    error, gate, report["gate"], [(r["obligation_id"], r["execution"], r["reason"]) for r in report["rows"]])
                with closing_connection(server.server_port) as conn:
                    conn.request("POST", "/api/v3/verify-stream", json.dumps(
                        {"folder": str(target), "registry": "registry.json", "privacy_mode": "SYNTHETIC_TEST"}),
                        {"Content-Type": "application/json", "X-Requested-With": "fetch"})
                    raw = conn.getresponse().read().decode("utf-8")
                    event = next(event for event in raw.split("\n\n") if event.startswith("event: done\n"))
                    stream = json.loads(event.split("data: ", 1)[-1])
                assert captured["gate"] == stream["gate"] == report["gate"]
                assert captured["context_fingerprint"] == stream["context_fingerprint"] == report["context_fingerprint"]
                reports[gate] = {"gate": gate, "context_fingerprint": report["context_fingerprint"],
                                 "haness_passed": business_passed(report), "stream_matched": True}
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
    return reports


def closing_connection(port):
    from contextlib import closing
    return closing(http.client.HTTPConnection("127.0.0.1", port, timeout=120))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    with tempfile.TemporaryDirectory(prefix="rattel-a3-pilot-") as temp:
        base = Path(temp)
        callable_root = base / "callable"
        shutil.copytree(ALPHA2 / "fixture", callable_root)
        pins = ",".join(row["approval_pin"] for row in read(ALPHA2 / "APPROVAL_REVISION.json")["rules"].values())
        callable_report = verify(callable_root, pins, "LOCAL_PRIVATE")
        assert callable_report["gate"] == "PASS", callable_report["gate"]
        correct, defective = base / "correct", base / "defective"
        correct_pins = prepare(correct, "correct")
        good = verify(correct, correct_pins, "SYNTHETIC_TEST")
        assert good["gate"] == "PASS", [(r["rule_id"], r["reason"]) for r in good["rows"]]
        pins = prepare(defective, "duplicate_debit")
        bad = verify(defective, pins, "SYNTHETIC_TEST")
        assert bad["gate"] == "FAIL", [(r["rule_id"], r["reason"]) for r in bad["rows"]]
        witness = next(r for r in bad["rows"] if r["rule_id"] == "inventory.reserve.idempotency" and r["capability"] == "http")
        replay = verify(defective, pins, "SYNTHETIC_TEST", replay=witness)
        assert replay["rows"][0]["replay"]["status"] == "MATCH"
        consumers = verify_consumers(correct, correct_pins, good, defective, pins, bad)
        write(args.out, {"callable": callable_report, "correct": good, "defective": bad,
                         "replay": replay, "consumers": consumers}, exclusive=True)
        print("Callable PASS · HTTP / synthetic data PASS · defective FAIL · replay MATCH")


if __name__ == "__main__":
    main()
