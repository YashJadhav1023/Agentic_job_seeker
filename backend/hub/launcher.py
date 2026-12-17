"""Run one owned process tree and publish its exit code after cleanup."""
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


class _Cancelled(BaseException):
    pass


class _WindowsJob:
    """A private job owns this launcher and all its future descendants.

    Assignment happens before starting work, so even descendants which create
    another session/job remain owned. Closing the launcher kills leftovers even
    if the launcher itself is forcibly terminated. No name/global job is used.
    """
    def __init__(self):
        import ctypes
        from ctypes import wintypes

        class BasicLimits(ctypes.Structure):
            _fields_ = [("process_time", ctypes.c_longlong), ("job_time", ctypes.c_longlong),
                        ("flags", wintypes.DWORD), ("min_working_set", ctypes.c_size_t),
                        ("max_working_set", ctypes.c_size_t), ("active_limit", wintypes.DWORD),
                        ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", wintypes.DWORD)]

        class Limits(ctypes.Structure):
            _fields_ = [("basic", BasicLimits), ("io", ctypes.c_ulonglong * 6),
                        ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                        ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]

        self.ctypes, self.wintypes = ctypes, wintypes
        kernel = self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        signatures = {
            "CreateJobObjectW": ((ctypes.c_void_p, wintypes.LPCWSTR), wintypes.HANDLE),
            "SetInformationJobObject": ((wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD), wintypes.BOOL),
            "AssignProcessToJobObject": ((wintypes.HANDLE, wintypes.HANDLE), wintypes.BOOL),
            "GetCurrentProcess": ((), wintypes.HANDLE),
            "QueryInformationJobObject": ((wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p), wintypes.BOOL),
            "OpenProcess": ((wintypes.DWORD, wintypes.BOOL, wintypes.DWORD), wintypes.HANDLE),
            "IsProcessInJob": ((wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)), wintypes.BOOL),
            "TerminateProcess": ((wintypes.HANDLE, wintypes.UINT), wintypes.BOOL),
            "TerminateJobObject": ((wintypes.HANDLE, wintypes.UINT), wintypes.BOOL),
            "WaitForSingleObject": ((wintypes.HANDLE, wintypes.DWORD), wintypes.DWORD),
            "CloseHandle": ((wintypes.HANDLE,), wintypes.BOOL),
        }
        for name, (arguments, result) in signatures.items():
            function = getattr(kernel, name)
            function.argtypes, function.restype = arguments, result
        self.handle = kernel.CreateJobObjectW(None, None)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = Limits()
        limits.basic.flags = 0x00002000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            error = ctypes.WinError(ctypes.get_last_error())
            kernel.CloseHandle(self.handle)
            raise error
        if not kernel.AssignProcessToJobObject(self.handle, kernel.GetCurrentProcess()):
            error = ctypes.WinError(ctypes.get_last_error())
            kernel.CloseHandle(self.handle)
            raise error  # Fail before executing a worker without tree ownership.

    def children(self):
        ctypes, capacity = self.ctypes, 64
        while capacity <= 65536:
            buffer = ctypes.create_string_buffer(8 + ctypes.sizeof(ctypes.c_size_t) * capacity)
            if self.kernel.QueryInformationJobObject(self.handle, 3, buffer, len(buffer), None):
                count = ctypes.c_ulong.from_buffer_copy(buffer, 4).value
                pids = (ctypes.c_size_t * count).from_buffer_copy(buffer, 8)
                return [pid for pid in pids if pid != os.getpid()]
            error = ctypes.get_last_error()
            if error != 234:  # ERROR_MORE_DATA
                raise ctypes.WinError(error)
            capacity *= 2
        raise RuntimeError("The worker tree exceeds the supported cleanup size")

    def stop(self, proc):
        deadline = time.monotonic() + 10
        while True:
            children = self.children()
            if not children:
                if proc is not None:
                    proc.wait(timeout=1)
                return
            for pid in children:
                handle = self.kernel.OpenProcess(0x00101001, False, pid)  # query, synchronize, terminate
                if not handle:
                    continue  # A process may have exited since the snapshot.
                try:
                    member = self.wintypes.BOOL()
                    if self.kernel.IsProcessInJob(handle, self.handle, self.ctypes.byref(member)) and member.value:
                        # Membership is checked using the opened process handle,
                        # so a recycled PID outside this private job is untouched.
                        self.kernel.TerminateProcess(handle, 124)
                finally:
                    self.kernel.CloseHandle(handle)
            if time.monotonic() >= deadline:
                raise RuntimeError("The owned Windows process tree did not stop")
            time.sleep(0.02)

    def abort(self):
        # If verification fails, terminate this entire private job (including
        # the launcher) instead of publishing a false completion marker.
        self.kernel.TerminateJobObject(self.handle, 125)
        os._exit(125)


class _PosixTree:
    """Track owned descendants across sessions; Linux adopts orphaned children."""
    def __init__(self):
        self.root = os.getpid()
        self.linux = sys.platform.startswith("linux")
        if self.linux:
            import ctypes
            libc = ctypes.CDLL(None, use_errno=True)
            libc.prctl.argtypes = (ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong)
            if libc.prctl(36, 1, 0, 0, 0):  # PR_SET_CHILD_SUBREAPER
                raise OSError(ctypes.get_errno(), "Cannot own orphaned worker descendants")

    def snapshot(self):
        rows = {}
        if self.linux:
            for entry in Path("/proc").glob("[0-9]*/stat"):
                try:
                    fields = entry.read_text().rsplit(")", 1)[1].split()
                    rows[int(entry.parent.name)] = (int(fields[1]), fields[19], fields[0])
                except (OSError, ValueError, IndexError):
                    pass
        else:
            output = subprocess.run(["ps", "-axo", "pid=,ppid=,lstart="], capture_output=True, text=True, timeout=2, check=True).stdout
            for line in output.splitlines():
                values = line.split(None, 2)
                if len(values) == 3:
                    rows[int(values[0])] = (int(values[1]), values[2], "")
        return rows

    def descendants(self, rows):
        owned = {self.root}
        while True:
            more = {pid for pid, row in rows.items() if row[0] in owned} - owned
            if not more:
                break
            owned.update(more)
        return {pid: rows[pid] for pid in owned if pid != self.root and rows[pid][2] != "Z"}

    def send(self, pid, identity, signum):
        import errno
        descriptor = None
        try:
            if self.linux and hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal"):
                try:
                    descriptor = os.pidfd_open(pid)
                except OSError as exc:
                    # Older kernels and container seccomp policies can reject
                    # pidfds even when this Python build exposes the function.
                    if exc.errno not in (errno.ENOSYS, errno.EINVAL, errno.EPERM, errno.ENODEV):
                        raise
            current = self.snapshot().get(pid)
            if not current or current[1] != identity[1] or current[2] == "Z":
                return
            if descriptor is not None:
                signal.pidfd_send_signal(descriptor, signum)
            else:
                os.kill(pid, signum)
        except ProcessLookupError:
            pass
        finally:
            if descriptor is not None:
                os.close(descriptor)

    def stop(self, proc):
        tracked = {}
        deadline = time.monotonic() + 10
        while True:
            rows = self.snapshot()
            owned = self.descendants(rows)
            # Keep identities for children already orphaned on non-Linux hosts.
            owned.update({pid: row for pid, row in tracked.items()
                          if pid in rows and rows[pid][1] == row[1] and rows[pid][2] != "Z"})
            if not owned:
                break
            # Freeze known workers before terminating so they cannot keep
            # spawning descendants while the tree is being cleaned up.
            for pid, row in owned.items():
                self.send(pid, row, signal.SIGSTOP)
            tracked.update(owned)
            more = self.descendants(self.snapshot())
            tracked.update(more)
            for pid, row in tracked.items():
                self.send(pid, row, signal.SIGKILL)
            if proc is not None:
                proc.poll()
            self.reap()
            if time.monotonic() >= deadline:
                raise RuntimeError("The owned POSIX process tree did not stop")
            time.sleep(0.02)
        if proc is not None:
            proc.poll()
        self.reap()

    @staticmethod
    def reap():
        while True:
            try:
                if os.waitpid(-1, os.WNOHANG)[0] == 0:
                    return
            except ChildProcessError:
                return


def main(arguments=None):
    arguments = sys.argv[1:] if arguments is None else arguments
    exitfile, argv = arguments[0], arguments[1:]
    code, proc, tree = 1, None, None
    timeout = float(os.environ.get("JOBHUB_RUN_TIMEOUT", "2700"))

    def cancelled(signum, frame):
        raise _Cancelled()

    if os.name != "nt":
        signal.signal(signal.SIGTERM, cancelled)
        signal.signal(signal.SIGINT, cancelled)
    try:
        tree = _WindowsJob() if os.name == "nt" else _PosixTree()
        proc = subprocess.Popen(argv, start_new_session=os.name != "nt")
        code = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f"\n[launcher] RUN TIMED OUT after {timeout:g}s: {' '.join(argv[:3])}", flush=True)
        code = 124
    except _Cancelled:
        code = 130
    except OSError as exc:
        print(f"launcher: cannot start {argv[:1]}: {exc}", flush=True)
        code = 127
    except Exception as exc:
        print(f"launcher: unexpected error {exc}", flush=True)
        code = 1
    finally:
        if os.name != "nt":
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            signal.signal(signal.SIGINT, signal.SIG_IGN)
        if tree is not None:
            try:
                tree.stop(proc)
            except Exception as exc:
                print(f"launcher: process-tree cleanup failed: {exc}", file=sys.stderr, flush=True)
                if os.name == "nt":
                    tree.abort()
                code = 125
        try:
            Path(exitfile).write_text(str(code), encoding="utf-8")
        except OSError as exc:
            print(f"launcher: failed to write exitfile {exitfile}: {exc}", file=sys.stderr)
        _release_application_tasks()
    return code


def _release_application_tasks():
    """The owned tree is gone (normal end, cancel, timeout or crash): finish application
    tasks still marked queued/running for runs that no longer have a live process."""
    if not os.environ.get("JOBHUB_RUN_ID"):
        return  # not a hub run; there is no application_tasks table to clean
    try:
        import selected_apply
        selected_apply.reconcile()
    except Exception as exc:
        print(f"launcher: application task cleanup failed: {exc}", file=sys.stderr, flush=True)
    try:  # nobody waits for this run's app requests any more: their links stop working and no answer is kept
        import attention
        attention.expire_run_requests(os.environ["JOBHUB_RUN_ID"])
    except Exception as exc:
        print(f"launcher: app request cleanup failed: {exc}", file=sys.stderr, flush=True)


if __name__ == "__main__":
    sys.exit(main())
