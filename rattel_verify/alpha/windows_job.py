"""Windows job-wide committed-memory limit and tree lifecycle, not a sandbox."""
import ctypes
import os
import time

if os.name == "nt":
    from ctypes import wintypes as W

    class BasicLimits(ctypes.Structure):
        _fields_ = [("per_process", ctypes.c_int64), ("per_job", ctypes.c_int64),
                    ("flags", W.DWORD), ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t),
                    ("active", W.DWORD), ("affinity", ctypes.c_size_t),
                    ("priority", W.DWORD), ("scheduling", W.DWORD)]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [("basic", BasicLimits), ("io", ctypes.c_uint64 * 6),
                    ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                    ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]

    class Accounting(ctypes.Structure):
        _fields_ = [("times", ctypes.c_int64 * 4), ("faults", W.DWORD), ("total", W.DWORD),
                    ("active", W.DWORD), ("terminated", W.DWORD)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    def bind(name, result, *args):
        fn = getattr(kernel, name)
        fn.restype, fn.argtypes = result, args
        return fn

    create = bind("CreateJobObjectW", W.HANDLE, ctypes.c_void_p, W.LPCWSTR)
    close = bind("CloseHandle", W.BOOL, W.HANDLE)
    configure = bind("SetInformationJobObject", W.BOOL, W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD)
    query = bind("QueryInformationJobObject", W.BOOL, W.HANDLE, ctypes.c_int,
                 ctypes.c_void_p, W.DWORD, ctypes.c_void_p)
    terminate = bind("TerminateJobObject", W.BOOL, W.HANDLE, W.UINT)
    assign = bind("AssignProcessToJobObject", W.BOOL, W.HANDLE, W.HANDLE)
    open_process = bind("OpenProcess", W.HANDLE, W.DWORD, W.BOOL, W.DWORD)

JOB_MEMORY = 0x200
KILL_ON_JOB_CLOSE = 0x2000


class Job:
    def __init__(self, limit_bytes):
        if os.name != "nt":
            raise OSError("Windows Job Objects unavailable")
        self.handle = create(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = ExtendedLimits()
        limits.basic.flags = JOB_MEMORY | KILL_ON_JOB_CLOSE
        limits.job_memory = limit_bytes
        try:
            if not configure(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise ctypes.WinError(ctypes.get_last_error())
        except BaseException:
            self.close()
            raise
        self.limit_bytes = limit_bytes

    def assign(self, pid):
        proc = open_process(0x100 | 0x001, False, pid)  # SET_QUOTA | TERMINATE
        if not proc:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not assign(self.handle, proc):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            close(proc)

    def peak_committed(self):
        limits = ExtendedLimits()
        if query(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits), None):
            return int(limits.peak_job)
        return None

    def drain(self):
        if not terminate(self.handle, 1):
            return False
        deadline = time.monotonic() + 2
        stats = Accounting()
        while time.monotonic() < deadline:
            if not query(self.handle, 1, ctypes.byref(stats), ctypes.sizeof(stats), None):
                return False
            if not stats.active:
                return True
            time.sleep(.02)
        return False

    def close(self):
        if self.handle:
            close(self.handle)
            self.handle = None
