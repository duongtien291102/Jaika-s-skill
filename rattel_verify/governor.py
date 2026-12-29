"""Sequential execution and sampled process-tree budgets. No kernel memory limit is implied."""
from contextvars import ContextVar
from dataclasses import dataclass, field
import os
import subprocess
import tempfile
import threading
import time

try:
    import psutil
except ImportError:
    psutil = None

active = ContextVar("rattel_budget", default=None)
slot = threading.BoundedSemaphore(1)


class BudgetExceeded(Exception):
    pass


class RequiredChildFailed(Exception):
    """The supported adapter's required subprocess could not complete."""


MEMORY_ERROR_EXIT = 86


@dataclass
class Budget:
    seconds: float = 300
    task_seconds: float = 120
    memory_mb: float = 2048
    output_bytes: int = 2 * 1024 * 1024
    cancel: object = None
    started: float = field(default_factory=time.monotonic)
    peak_bytes: int = 0
    strict_children: bool = False
    child_failure: str | None = None

    def check(self):
        if self.cancel and self.cancel():
            raise BudgetExceeded("CANCELLED")
        if time.monotonic() - self.started >= self.seconds:
            raise BudgetExceeded("RUN_TIMEOUT")

    def stats(self):
        return dict(duration_s=round(time.monotonic()-self.started, 3), peak_sampled_rss_bytes=self.peak_bytes or None,
                    ram_measurement="sampled process tree RSS" if psutil else "RESOURCE_MONITOR_UNAVAILABLE",
                    hard_memory_limit=False,
                    memory_budget_mb=self.memory_mb, concurrency=1)


def run(cmd, *, input=None, timeout=120, cwd=None, env=None, encoding="utf-8",
        memory_error_exit=None, **options):
    budget = active.get()
    if budget is None:
        return subprocess.run(cmd, input=input, timeout=timeout, cwd=cwd, env=env, encoding=encoding, **options)
    from contextlib import ExitStack
    budget.check()
    with ExitStack() as stack:
        stdin, stdout, stderr = [stack.enter_context(tempfile.TemporaryFile()) for _ in range(3)]
        if input:
            stdin.write(input.encode(encoding))
        stdin.seek(0)
        proc = subprocess.Popen(cmd, stdin=stdin, stdout=stdout, stderr=stderr, env=env, cwd=cwd,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                start_new_session=os.name != "nt")
        started = time.monotonic()
        known = {}
        try:
            while True:
                budget.check()
                if psutil:
                    parent = psutil.Process()
                    procs = [parent, *parent.children(recursive=True)]
                    rss = 0
                    for child in procs:
                        try:
                            rss += child.memory_info().rss
                        except psutil.NoSuchProcess:
                            pass
                    budget.peak_bytes = max(rss, budget.peak_bytes)
                    try:
                        for child in psutil.Process(proc.pid).children(recursive=True):
                            known[child.pid] = child
                    except psutil.NoSuchProcess:
                        pass
                    if rss > budget.memory_mb * 1024**2:
                        raise BudgetExceeded("MEMORY_BUDGET")
                if os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size > budget.output_bytes:
                    raise BudgetExceeded("OUTPUT_BUDGET")
                if time.monotonic()-started >= min(timeout, budget.task_seconds):
                    raise BudgetExceeded("TASK_TIMEOUT")
                if proc.poll() is not None:
                    break
                time.sleep(0.04)
        finally:
            if proc.poll() is None:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                else:
                    import signal
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                proc.kill()
                proc.wait()
            for child in known.values():
                try:
                    child.kill()
                except psutil.NoSuchProcess:
                    pass
        if budget.strict_children and proc.returncode:
            if memory_error_exit is not None and proc.returncode == memory_error_exit:
                budget.child_failure = "RESOURCE_LIMIT"
                raise BudgetExceeded("CHILD_MEMORY_ERROR")
            budget.child_failure = "ERROR"
            raise RequiredChildFailed("REQUIRED_CHILD_FAILED")
        stdout.seek(0)
        stderr.seek(0)
        return subprocess.CompletedProcess(cmd, proc.returncode, stdout.read().decode(encoding,"replace"),
                                           stderr.read().decode(encoding,"replace"))
