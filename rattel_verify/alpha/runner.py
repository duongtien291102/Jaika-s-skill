"""Bounded one-task subprocess. The worker waits for a request after assignment."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

from .windows_job import Job
from ..capture import Capture, start_input

OUTPUT_LIMIT = 128 * 1024
PACKAGE_ROOT = str(Path(__file__).resolve().parents[2])
BOOTSTRAP = ("import sys; request=sys.stdin.buffer.readline(8193); "
             "sys.path.insert(0,sys.argv[1]); "
             "from rattel_verify.alpha.worker import main; main(request)")


def execute(request, seconds, memory_bytes, cancelled, require_job=False, bootstrap=BOOTSTRAP):
    """No project code runs in the parent or before the worker receives stdin."""
    from ..governor import psutil
    from ..project_runner import _build_safe_env

    start = time.monotonic()
    result, status, rss, committed = {}, "COMPLETE", None, None
    job = None
    attached = False
    if os.name == "nt":
        try:
            job = Job(memory_bytes)
        except OSError:
            return "BLOCKED", {"reason": "JOB_SETUP_FAILED"}, {"hard_memory_limit": False}
    elif require_job or request.get("capability") in ("unittest", "fuzz"):
        return "BLOCKED", {"reason": "JOB_UNAVAILABLE"}, {"hard_memory_limit": False}
    data = json.dumps(request).encode("utf-8") + b"\n"
    if len(data) > 8192:
        if job:
            job.close()
        return "BLOCKED", {"reason": "REQUEST_LIMIT"}, {"hard_memory_limit": False}
    try:
        with tempfile.TemporaryDirectory(prefix="rattel-alpha-") as tmp:
            env = _build_safe_env()
            env.update(TEMP=tmp, TMP=tmp)
            if request.get("privacy_mode") == "SYNTHETIC_TEST":
                env.update(HOME=tmp, USERPROFILE=tmp, APPDATA=tmp, LOCALAPPDATA=tmp)
            proc = subprocess.Popen([sys.executable, "-I", "-B", "-c", bootstrap, PACKAGE_ROOT],
                                    cwd=sys.base_prefix, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, start_new_session=os.name != "nt",
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            capture = Capture(OUTPUT_LIMIT, proc.stdout)
            writer = None
            try:
                if job:
                    try:
                        job.assign(proc.pid)
                        attached = True
                    except OSError:
                        return "BLOCKED", {"reason": "JOB_ASSIGNMENT_FAILED"}, {"hard_memory_limit": False}
                if cancelled():
                    return "CANCELLED", {}, {"job_limit_applied": attached}
                writer = start_input(proc, data)
                parent = None
                if psutil:
                    try:
                        parent = psutil.Process(proc.pid)
                    except psutil.Error:
                        pass
                while True:
                    if cancelled():
                        status = "CANCELLED"
                    elif time.monotonic() - start >= seconds:
                        status = "TIMEOUT"
                    elif capture.overflow:
                        status = "RESOURCE_LIMIT"
                    if status != "COMPLETE" or proc.poll() is not None:
                        break
                    if parent:
                        try:
                            observed = sum(p.memory_info().rss for p in [parent, *parent.children(recursive=True)])
                            rss = max(rss or 0, observed)
                            if observed > memory_bytes:
                                status = "RESOURCE_LIMIT"
                                break
                        except psutil.Error:
                            pass
                    time.sleep(.04)
            finally:
                if job:
                    committed = job.peak_committed() if attached else None
                    if attached and not job.drain():
                        status, result = "ERROR", {"reason": "JOB_CLEANUP_FAILED"}
                    job.close()
                if os.name != "nt":
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                if proc.poll() is None:
                    proc.kill()
                proc.wait()
                if writer is not None:
                    writer.join(timeout=.5)
                elif not proc.stdin.closed:
                    proc.stdin.close()
            if status == "COMPLETE":
                text, = capture.collect()
                if capture.overflow:
                    status = "RESOURCE_LIMIT"
                else:
                    try:
                        result = json.loads(text)
                        if not isinstance(result, dict) or proc.returncode:
                            result, status = {}, "ERROR"
                        elif result.pop("memory_error", False):
                            status = "RESOURCE_LIMIT"
                    except (UnicodeError, ValueError):
                        status = "ERROR"
    except OSError:
        status, result = "ERROR", {"reason": "WORKER_IO_FAILED"}
    finally:
        if job:
            job.close()
    # Configuration/assignment is recorded separately from a measured enforcement claim.
    return status, result, {"elapsed_ms": round((time.monotonic() - start) * 1000),
                            "job_limit_applied": attached, "committed_limit_bytes": memory_bytes if attached else None,
                            "peak_job_committed_bytes": committed, "peak_sampled_rss_bytes": rss,
                            "rss_available": psutil is not None}
