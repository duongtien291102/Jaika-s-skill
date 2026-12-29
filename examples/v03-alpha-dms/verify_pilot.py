"""Exercise the Alpha 2 synthetic DMS controls using actual CLI and Haness HTTP transport."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from unittest.mock import patch

import build_fixture
from ns_harness.task_runner import run_task
from rattel_verify.server import create_server


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_bytes((json.dumps(value, indent=2, ensure_ascii=True) + "\n").encode())


def cli(root, env, expected, extra=()):
    response = subprocess.run([sys.executable, "-B", "-m", "rattel_verify", "verify-v3", str(root),
                               "--registry", "registry.json", *extra], env=dict(os.environ, **env),
                              capture_output=True, timeout=150)
    if response.returncode != expected:
        raise RuntimeError(response.stderr.decode(errors="replace") or response.stdout.decode(errors="replace"))
    return json.loads(response.stdout)


def haness(root, env, manifest, pins):
    task = {"task_id": "inventory-check", "workspace_root": str(root), "allowed_paths": ["inventory.py"],
            "test_files": ["*.sts.json"], "forbidden_files": [".env"], "requires": [], "ensures": []}
    specs = root / "specs"
    specs.mkdir()
    write(specs / "inventory-check.json", task)
    manifest_paths = sorted(p.name for p in root.glob("*.json"))
    write(manifest, {"version": 1, "registry": "registry.json",
                     "files": {p: sha256((root / p).read_bytes()).hexdigest() for p in manifest_paths}})
    server = create_server("127.0.0.1", 0, root)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def check(approvals):
        with patch.dict(os.environ, dict(env, RATTEL_BUSINESS_APPROVALS=approvals,
                                        RATTEL_HANESS_BUSINESS_MANIFEST=str(manifest))):
            result = run_task(spec_id="inventory-check", prompt="Verify synthetic inventory",
                              workspace_root=root, use_demo=True, keep_spec=True,
                              rattel_url=f"http://127.0.0.1:{server.server_port}")
        return {"passed": result["passed"], "gate": result["verify_report"]["gate"],
                "integrity": result["integrity"]["passed"]}

    try:
        passes = check(pins)
        pending = check("")
        assert passes == {"passed": True, "gate": "PASS", "integrity": True}, passes
        assert pending == {"passed": False, "gate": "NEEDS_REVIEW", "integrity": True}, pending
        return {"approved": passes, "pending": pending}
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    with tempfile.TemporaryDirectory(prefix="rattel-a2-dms-") as td:
        base = Path(td)
        correct_root = base / "correct"
        approval = read(build_fixture.ROOT.parent / "APPROVAL_REVISION.json")
        shutil.copytree(build_fixture.ROOT, correct_root)
        pins = ",".join(r["approval_pin"] for r in approval["rules"].values())
        correct_env = {"RATTEL_TRUSTED_PROJECT": str(correct_root), "RATTEL_BUSINESS_APPROVALS": pins}
        correct = cli(correct_root, correct_env, 0)
        assert correct["gate"] == "PASS" and len(correct["rows"]) == 5
        haness_report = haness(correct_root, correct_env, base / "protected.json", pins)
        mutant = base / "mutant"
        shutil.copytree(build_fixture.ROOT, mutant)
        target = mutant / "inventory.py"
        raw = target.read_bytes()
        old = b'if existing:\r\n            accepted = existing["quantity"] == quantity'
        if old not in raw:
            old = old.replace(b"\r\n", b"\n")
        assert old in raw
        target.write_bytes(raw.replace(old, b'if existing:\n            accepted = False', 1))
        build_fixture.ROOT = mutant
        lab_pins = ",".join(build_fixture.build().values())
        env = {"RATTEL_TRUSTED_PROJECT": str(mutant), "RATTEL_BUSINESS_APPROVALS": lab_pins}
        defective = cli(mutant, env, 1)
        row = next(row for row in defective["rows"] if row["rule_id"] == "inventory.reserve.idempotency")
        assert row["verdict"] == "VIOLATED", row
        artifact = base / "evidence-row.json"
        write(artifact, row)
        replay = cli(mutant, env, 0, ("--seed", "9", "--replay", str(artifact)))
        assert replay["rows"][0]["replay"]["status"] == "MATCH", replay
        write(args.out, {"correct": correct, "defective": defective, "replay": replay, "haness": haness_report})


if __name__ == "__main__":
    main()
