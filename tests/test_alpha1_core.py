import contextlib
import hashlib
import http.client
import importlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from rattel_verify.alpha.core import authentic, gate, run
from rattel_verify.alpha.schema import revision
from rattel_verify.alpha.runner import execute
from rattel_verify.cli import main
from rattel_verify.server import create_server


def fixture(root, *, bad=False, provenance="USER_CONFIRMED", cap="smt"):
    pred = "lambda result,x: result==x+1"
    source = "@contract(ensures=" + pred + ")\ndef add(x:int): return " + ("x" if bad else "x+1")
    (root/"app.py").write_text(source)
    mapping = {"target":"add", "requires":None, "ensures":pred}
    spec = {"version":1,"rules":{"inventory.add":{"1":dict(mapping, fixture="app.py")}}}
    raw = json.dumps(spec).encode()
    (root/"spec.json").write_bytes(raw)
    approval = {"state":"APPROVED","by":"Synthetic fixture reviewer"}
    (root/"oracle.json").write_text(json.dumps(dict(mapping, approval=approval)))
    rule = dict(id="inventory.add",version=1,provenance=provenance,approval=approval,spec="spec.json",
                spec_hash=hashlib.sha256(raw).hexdigest(), scope="synthetic increment model",
                assumptions=[], exceptions=[])
    rule["revision_hash"] = revision(rule)
    ob = dict(id="check",rule=rule["id"],version=1,rule_revision=rule["revision_hash"],required=True,applicable=True,reason="pilot",
              capability=cap,fixture="app.py",oracle="oracle.json",dependencies=[],budget={"seconds":8})
    document = {"schema_version":1,"mode":"synthetic","rules":[rule],"obligations":[ob]}
    (root/"registry.json").write_text(json.dumps(document))
    return document


class GatePolicy(unittest.TestCase):
    def test_matrix(self):
        verified = dict(capability="smt", applicable=True, required=True, execution="COMPLETE", verdict="VERIFIED",
                        evidence_type="FORMAL_PROOF", oracle_approved=True, valid=True)
        optional_fail = dict(verified,required=False,verdict="VIOLATED",evidence_type="FORMAL_COUNTEREXAMPLE")
        rows = [
            ([], "NOT_EVALUATED"),
            ([dict(verified,applicable=False)], "NOT_EVALUATED"),
            ([dict(verified,required=False)], "NOT_EVALUATED"),
            ([verified], "PASS"),
            ([verified,optional_fail], "FAIL"),
            ([verified,dict(optional_fail,valid=False)], "PASS"),
            ([dict(verified,evidence_type="OBSERVED_TEST")], "INCOMPLETE"),
            ([dict(verified,evidence_type="SMOKE_ONLY")], "INCOMPLETE"),
            ([dict(verified,oracle_approved=False)], "NEEDS_REVIEW"),
            ([dict(verified,execution="ERROR",verdict="VIOLATED")], "INCOMPLETE"),
        ]
        rows += [([dict(verified,execution=s)],"INCOMPLETE") for s in
                 ("TIMEOUT","CANCELLED","RESOURCE_LIMIT","BLOCKED","STALE","UNSUPPORTED")]
        for records, expected in rows:
            with self.subTest(records=records):
                self.assertEqual(gate(records),expected)


class AlphaExecution(unittest.TestCase):
    def test_approved_and_stale(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            fixture(root)
            first=run(root,"registry.json",seed=1)
            again=run(root,"registry.json",seed=2)
            self.assertEqual(first["gate"],"PASS",first)
            self.assertNotEqual(first["run_id"],again["run_id"])
            self.assertEqual(first["context_fingerprint"],again["context_fingerprint"])
            self.assertTrue(authentic(first["rows"][0],again["context_fingerprint"]))
            fixture(root,bad=True)
            wrong=run(root,"registry.json")
            self.assertEqual(wrong["gate"],"FAIL",wrong)
            self.assertEqual(wrong["rows"][0]["evidence_type"],"FORMAL_COUNTEREXAMPLE")
            self.assertFalse(authentic(first["rows"][0],wrong["context_fingerprint"]))
            self.assertFalse(authentic({"passed":True},wrong["context_fingerprint"]))
            self.assertFalse(authentic(dict(first["rows"][0],verdict="VIOLATED"),first["context_fingerprint"]))

    def test_oracle_dependency_and_capability(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            fixture(root,provenance="AI_PROPOSED")
            self.assertEqual(run(root,"registry.json")["gate"],"NEEDS_REVIEW")
            doc=fixture(root,cap="missing")
            dep=dict(doc["obligations"][0],id="second",dependencies=["check"],capability="smt")
            doc["obligations"].append(dep)
            (root/"registry.json").write_text(json.dumps(doc))
            report=run(root,"registry.json")
            self.assertEqual(report["gate"],"INCOMPLETE")
            self.assertEqual([row["reason"] for row in report["rows"]],["CAPABILITY_UNAVAILABLE","DEPENDENCY_UNSATISFIED"])
            doc["obligations"][0]["dependencies"]=["second"]
            (root/"registry.json").write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError,"cycle"):
                run(root,"registry.json")

            doc = fixture(root)
            from rattel_verify.alpha.adapters import package_version
            with patch("rattel_verify.alpha.adapters.package_version",
                       side_effect=lambda name: None if name == "z3-solver" else package_version(name)):
                report = run(root, "registry.json")
                self.assertEqual(report["gate"], "INCOMPLETE")
                self.assertEqual(report["rows"][0]["reason"], "CAPABILITY_UNAVAILABLE")
            doc["obligations"] = []
            (root / "registry.json").write_text(json.dumps(doc))
            self.assertEqual(run(root, "registry.json")["gate"], "NOT_EVALUATED")

    def test_revision_pin_and_fixture_scope(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            doc = fixture(root)
            (root / "second.py").write_bytes((root / "app.py").read_bytes())
            doc["obligations"][0]["fixture"] = "second.py"
            (root / "registry.json").write_text(json.dumps(doc))
            self.assertEqual(run(root, "registry.json")["gate"], "NEEDS_REVIEW")
            rule = doc["rules"][0]
            rule["scope"] = "edited scope"
            rule["revision_hash"] = revision(rule)
            (root / "registry.json").write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError, "revision mismatch"):
                run(root, "registry.json")

    def test_cli_api_sse(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            fixture(root,bad=True)
            output=io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main(["verify-v3",td,"--registry","registry.json"]),1)
            server=create_server("127.0.0.1",0,root)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                results=[]
                for suffix in ("","-stream"):
                    with contextlib.closing(http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=20)) as conn:
                        conn.request("POST","/api/v3/verify"+suffix,json.dumps({"folder":td,"registry":"registry.json"}),
                                     {"Content-Type":"application/json","X-Requested-With":"fetch"})
                        response=conn.getresponse()
                        self.assertEqual(response.status,200)
                        content=response.read().decode()
                        if suffix:
                            frame=next(f for f in content.split("\n\n") if f.startswith("event: done\n"))
                            content=frame.split("data: ",1)[1]
                        results.append(json.loads(content))
                reference=json.loads(output.getvalue())
                for result in results:
                    self.assertEqual(result["gate"],reference["gate"])
                    self.assertEqual(result["context_fingerprint"],reference["context_fingerprint"])
                    self.assertEqual(result["rows"][0]["verdict"],reference["rows"][0]["verdict"])
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    @unittest.skipUnless(os.name=="nt","Windows runtime adapter")
    def test_untrusted_and_stream_cancel(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            doc=fixture(root,cap="unittest")
            doc["obligations"][0]["fixture"]="test_slow.py"
            (root/"registry.json").write_text(json.dumps(doc))
            marker=root/"started"
            (root/"test_slow.py").write_text(
                "import pathlib,time,unittest\nclass Slow(unittest.TestCase):\n"
                " def test_wait(self):\n"
                f"  pathlib.Path({str(marker)!r}).touch()\n"
                "  time.sleep(30)\n")
            with patch.dict(os.environ,{"RATTEL_TRUSTED_PROJECT":""}):
                denied=run(root,"registry.json")
                self.assertEqual(denied["rows"][0]["reason"],"UNTRUSTED_PROJECT")
                self.assertFalse(marker.exists())
            with patch.dict(os.environ, {"RATTEL_TRUSTED_PROJECT": td}):
                pending = run(root, "registry.json")
                self.assertEqual(pending["gate"], "NEEDS_REVIEW")
                self.assertFalse(marker.exists())
            spec = json.loads((root / "spec.json").read_bytes())
            mapping = spec["rules"]["inventory.add"]["1"]
            mapping.update(fixture="test_slow.py", executable_sha256=hashlib.sha256(
                (root / "test_slow.py").read_bytes()).hexdigest())
            spec_bytes = json.dumps(spec).encode()
            (root / "spec.json").write_bytes(spec_bytes)
            rule = doc["rules"][0]
            rule["spec_hash"] = hashlib.sha256(spec_bytes).hexdigest()
            rule["revision_hash"] = revision(rule)
            doc["obligations"][0]["rule_revision"] = rule["revision_hash"]
            (root / "registry.json").write_text(json.dumps(doc))
            server=create_server("127.0.0.1",0,root)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                with patch.dict(os.environ,{"RATTEL_TRUSTED_PROJECT":td}), contextlib.closing(
                        http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=18)) as conn:
                    headers={"Content-Type":"application/json","X-Requested-With":"fetch"}
                    conn.request("POST","/api/v3/verify-stream",
                                 json.dumps({"folder":td,"registry":"registry.json"}),headers)
                    resp=conn.getresponse()
                    self.assertEqual(resp.status,200)
                    self.assertEqual(resp.readline().strip(),b"event: job")
                    job=json.loads(resp.readline()[6:])
                    for _ in range(100):
                        if marker.exists():
                            break
                        time.sleep(.04)
                    self.assertTrue(marker.exists())
                    with contextlib.closing(http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)) as ctl:
                        ctl.request("POST","/api/cancel",json.dumps(job),headers)
                        self.assertTrue(json.loads(ctl.getresponse().read())["cancelled"])
                    data=resp.read().decode()
                    frame=next(f for f in data.split("\n\n") if f.startswith("event: done\n"))
                    result=json.loads(frame.split("data: ",1)[1])
                    self.assertEqual(result["rows"][0]["execution"],"CANCELLED")
                    self.assertEqual(result["gate"],"INCOMPLETE")
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

    @unittest.skipUnless(os.name == "nt", "Windows runtime adapter")
    def test_required_child_failure_and_resource_status(self):
        for cap, name, code, status in (
            ("unittest", "test_case.py",
             "import unittest\nclass Case(unittest.TestCase):\n def test_case(self): self.fail('control')\n",
             "ERROR"),
            ("fuzz", "app.py", "def sample(x: int): raise MemoryError()\n", "RESOURCE_LIMIT"),
        ):
            with self.subTest(cap=cap), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                doc = fixture(root, cap=cap)
                (root / name).write_text(code, encoding="utf-8")
                spec = json.loads((root / "spec.json").read_bytes())
                mapping = spec["rules"]["inventory.add"]["1"]
                mapping.update(fixture=name, executable_sha256=hashlib.sha256((root / name).read_bytes()).hexdigest())
                raw = json.dumps(spec).encode()
                (root / "spec.json").write_bytes(raw)
                rule = doc["rules"][0]
                rule["spec_hash"] = hashlib.sha256(raw).hexdigest()
                rule["revision_hash"] = revision(rule)
                doc["obligations"][0].update(fixture=name, rule_revision=rule["revision_hash"])
                (root / "registry.json").write_text(json.dumps(doc), encoding="utf-8")
                with patch.dict(os.environ, {"RATTEL_TRUSTED_PROJECT": td}):
                    report = run(root, "registry.json")
                self.assertEqual(report["gate"], "INCOMPLETE", report)
                self.assertEqual(report["rows"][0]["execution"], status, report)

    def test_runtime_adapter_cannot_qualify_formal_result(self):
        from rattel_verify.alpha.adapters import FoundationAdapter

        class InvalidAdapter(FoundationAdapter):
            def execute(self, *args):
                return "COMPLETE", {"verdict": "VERIFIED", "type": "FORMAL_PROOF"}, {}

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fixture(root, cap="ast")
            result = run(root, "registry.json", adapter=InvalidAdapter())
            self.assertEqual(result["gate"], "INCOMPLETE")
            self.assertEqual(result["rows"][0]["reason"], "UNEXPECTED_ADAPTER_EVIDENCE")

    def test_boundary_and_legacy(self):
        from rattel_verify.alpha import core
        for file in Path(core.__file__).parent.glob("*.py"):
            source=file.read_text()
            self.assertNotIn("import ns_harness",source)
            self.assertNotIn("from PySide",source)
        from rattel_verify.history import report_items
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            (p/"1.json").write_text(json.dumps({"passed":True,"items":[{"kind":"pass","title":"legacy"}]}))
            self.assertEqual(report_items("1",p)[0]["title"],"legacy")
            self.assertFalse(authentic(json.loads((p/"1.json").read_text()),"current"))


@unittest.skipUnless(os.name=="nt","Windows job test")
class JobTests(unittest.TestCase):
    def test_assignment_failure_closed(self):
        with patch("rattel_verify.alpha.runner.Job.assign",side_effect=OSError):
            status, details, _=execute({}, 2, 96*1024**2, lambda:False, True)
        self.assertEqual((status,details["reason"]),("BLOCKED","JOB_ASSIGNMENT_FAILED"))

    def test_commit_limit(self):
        code="""import sys,json,subprocess
sys.stdin.readline()
child = subprocess.run([sys.executable,'-I','-c', 'x = bytearray(128 * 1024 * 1024)'],capture_output=True)
print(json.dumps({'denied':child.returncode != 0 and b'MemoryError' in child.stderr}))
"""
        status, out, metrics=execute({}, 8, 72*1024**2, lambda:False, True, bootstrap=code)
        self.assertEqual(status,"COMPLETE")
        self.assertTrue(out["denied"],out)
        self.assertTrue(metrics["job_limit_applied"])

    def test_breakaway_request_cannot_escape(self):
        import psutil
        code = """import json,subprocess,sys
sys.stdin.readline()
try:
    child = subprocess.Popen([sys.executable, '-I', '-c', 'import time;time.sleep(20)'],
                             creationflags=0x01000000)
    result = {'pid':child.pid}
except OSError as exc:
    result = {'winerror':exc.winerror}
print(json.dumps(result))
"""
        status, output, metrics = execute({}, 8, 128 * 1024**2, lambda: False, True, bootstrap=code)
        self.assertEqual(status, "COMPLETE")
        self.assertTrue(metrics["job_limit_applied"])
        if "pid" in output:
            try:
                child = psutil.Process(output["pid"])
                child.wait(timeout=2)
            except psutil.NoSuchProcess:
                pass
            self.assertFalse(psutil.pid_exists(output["pid"]))
        else:
            self.assertEqual(output, {"winerror": 5})

    def test_kill_on_close_only(self):
        from rattel_verify.alpha.windows_job import Job
        import psutil
        job = Job(96 * 1024**2)
        child = subprocess.Popen(
            [sys.executable, "-I", "-c",
             "import sys,time; sys.stdin.readline(); print('ready', flush=True); time.sleep(20)"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )
        try:
            job.assign(child.pid)
            child.stdin.write(b"go\n")
            child.stdin.flush()
            self.assertEqual(child.stdout.readline().strip(), b"ready")
            job.close()
            child.wait(timeout=5)
            self.assertFalse(psutil.pid_exists(child.pid))
        finally:
            job.close()
            if child.poll() is None:
                child.kill()
                child.wait()
            child.stdin.close()
            child.stdout.close()

    def test_timeout_cancel_and_close_reap_child(self):
        import psutil
        for wanted in ("TIMEOUT","CANCELLED","COMPLETE"):
            with self.subTest(wanted=wanted), tempfile.TemporaryDirectory() as d:
                pidfile=Path(d)/"pid"
                code="""import sys,json,subprocess,time,pathlib
p=json.loads(sys.stdin.readline())
child=subprocess.Popen([sys.executable,'-I','-c','import time;time.sleep(20)'])
pathlib.Path(p['file']).write_text(str(child.pid))
print('{}',flush=True)
if p['wait']: time.sleep(20)
"""
                status, _, metrics=execute({"file":str(pidfile),"wait":wanted!="COMPLETE"},
                                           1.6, 128*1024**2, lambda:wanted=="CANCELLED" and pidfile.exists(),
                                           True, bootstrap=code)
                self.assertEqual(status,wanted)
                self.assertTrue(metrics["job_limit_applied"])
                pid=int(pidfile.read_text())
                for _ in range(30):
                    if not psutil.pid_exists(pid):
                        break
                    time.sleep(.05)
                self.assertFalse(psutil.pid_exists(pid),pid)
