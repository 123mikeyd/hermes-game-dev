"""Windows-only, shell-free runner for trusted local delivery QA executables.

CreateProcessW assigns the new process to our private job *during creation*
(PROC_THREAD_ATTRIBUTE_JOB_LIST, Windows 10+). There is no uncontained or
suspended child to recover if setup fails or the supervisor itself dies.
"""
import ctypes as C
from ctypes import wintypes as W
from contextlib import ExitStack, contextmanager
import math
import os
from pathlib import Path
import subprocess
import sys
import time

if sys.platform == 'win32':
    import _winapi
    import msvcrt

SIZE = C.c_size_t
PTR = C.c_void_p
DWORD = W.DWORD
HANDLE = W.HANDLE
LOG_LIMIT = 1 << 20


class _BasicLimits(C.Structure):
    _fields_ = [('process_time', C.c_int64), ('job_time', C.c_int64), ('flags', DWORD),
                ('min_ws', SIZE), ('max_ws', SIZE), ('active_limit', DWORD),
                ('affinity', SIZE), ('priority', DWORD), ('scheduling', DWORD)]


class _Limits(C.Structure):
    _fields_ = [('basic', _BasicLimits), ('io', C.c_uint64 * 6), ('memory', SIZE * 4)]


class _Accounting(C.Structure):
    _fields_ = [('times', C.c_int64 * 4), ('faults', DWORD), ('total', DWORD),
                ('active', DWORD), ('terminated', DWORD)]


class _Startup(C.Structure):
    # STARTUPINFOEXW contains STARTUPINFOW followed by the attribute list.
    _fields_ = [('cb', DWORD), ('reserved', PTR), ('desktop', PTR), ('title', PTR),
                ('geometry', DWORD * 7), ('flags', DWORD), ('show', W.WORD),
                ('reserved_size', W.WORD), ('reserved_bytes', PTR),
                ('stdin', HANDLE), ('stdout', HANDLE), ('stderr', HANDLE), ('attrs', PTR)]


class _Process(C.Structure):
    _fields_ = [('process', HANDLE), ('thread', HANDLE), ('pid', DWORD), ('tid', DWORD)]


def _kernel():
    k = C.WinDLL('kernel32', use_last_error=True)
    signatures = {
        'CreateJobObjectW': (HANDLE, PTR, W.LPCWSTR),
        'SetInformationJobObject': (W.BOOL, HANDLE, C.c_int, PTR, DWORD),
        'QueryInformationJobObject': (W.BOOL, HANDLE, C.c_int, PTR, DWORD, PTR),
        'TerminateJobObject': (W.BOOL, HANDLE, W.UINT),
        'InitializeProcThreadAttributeList': (W.BOOL, PTR, DWORD, DWORD, C.POINTER(SIZE)),
        'UpdateProcThreadAttribute': (W.BOOL, PTR, DWORD, SIZE, PTR, SIZE, PTR, PTR),
        'DeleteProcThreadAttributeList': (None, PTR),
        'CreateProcessW': (W.BOOL, W.LPCWSTR, W.LPWSTR, PTR, PTR, W.BOOL, DWORD,
                           PTR, W.LPCWSTR, C.POINTER(_Startup), C.POINTER(_Process)),
        'CloseHandle': (W.BOOL, HANDLE),
    }
    for name, (result, *arguments) in signatures.items():
        fn = getattr(k, name)
        fn.restype, fn.argtypes = result, arguments
    return k


def _check(value):
    if not value:
        raise C.WinError(C.get_last_error())
    return value


@contextmanager
def _attributes(k, std_handles, job):
    size = SIZE()
    if k.InitializeProcThreadAttributeList(None, 2, 0, C.byref(size)) or C.get_last_error() != 122:
        raise OSError('Cannot size process attribute list')
    buf = C.create_string_buffer(size.value)
    _check(k.InitializeProcThreadAttributeList(buf, 2, 0, C.byref(size)))
    try:
        handles = (HANDLE * 2)(*std_handles)
        jobs = (HANDLE * 1)(job)
        for key, array in [(0x20002, handles), (0x2000D, jobs)]:
            _check(k.UpdateProcThreadAttribute(buf, 0, key, array, C.sizeof(array), None, None))
        yield C.cast(buf, PTR)
    finally:
        k.DeleteProcThreadAttributeList(buf)


def _spawn(k, job, pi, argv, cwd, env, write_fd):
    cmd = C.create_unicode_buffer(subprocess.list2cmdline(argv))
    block = C.create_unicode_buffer('\0'.join(f'{key}={env[key]}' for key in sorted(env, key=str.upper)) + '\0')
    with open(os.devnull, 'rb') as stdin:
        ih, oh = [msvcrt.get_osfhandle(fd) for fd in (stdin.fileno(), write_fd)]
        with _attributes(k, (ih, oh), job) as attrs:
            si = _Startup(cb=C.sizeof(_Startup), flags=0x100, stdin=ih, stdout=oh, stderr=oh, attrs=attrs)
            # The handle allowlist excludes the job (and every unrelated handle).
            os.set_handle_inheritable(ih, True)
            os.set_handle_inheritable(oh, True)
            try:
                flags = 0x80000 | 0x400 | 0x08000000  # extended startup, Unicode env, no console
                _check(k.CreateProcessW(None, cmd, None, None, True, flags, block,
                                        str(cwd), C.byref(si), C.byref(pi)))
            finally:
                os.set_handle_inheritable(oh, False)


def _active(k, job):
    acct = _Accounting()
    _check(k.QueryInformationJobObject(job, 1, C.byref(acct), C.sizeof(acct), None))
    return acct.active


def _stop(k, job):
    _check(k.TerminateJobObject(job, 1))
    # Accounting goes to zero as termination begins, before descendants
    # release their working directories and process handles become signaled.
    if _winapi.WaitForSingleObject(job, 5000) != 0 or _active(k, job):
        raise TimeoutError('Job termination could not be verified')


def _chunk(fd):
    try:
        available, _ = _winapi.PeekNamedPipe(msvcrt.get_osfhandle(fd), 0)
    except BrokenPipeError:
        return b''
    return os.read(fd, min(65536, available)) if available else b''


def run(argv: list[str], cwd: Path, env: dict, timeout: float, log: Path) -> dict:
    """Capture merged stdout/stderr, retaining the first 1 MiB in a new binary log.

    argv is passed without a shell; cwd and env are the child's working directory
    and complete environment. timeout is the positive root runtime in seconds.
    Helpers get up to 100 ms to exit after the root, within that same deadline.

    Returns pid, exit_code (actual Windows DWORD), timed_out (root hit deadline),
    forced (the job still had active members at termination), clean (verified job
    termination), bytes_seen, bytes_logged and truncated. A zero root exit is
    not a clean release pass if forced is true. Bytes beyond the limit are
    drained and counted, not stored in memory or written to another file.

    Setup/launch/I/O/verification errors raise; interrupts propagate after
    rollback. Partial logs from failed attempts are not reused or overwritten.
    """
    if sys.platform != 'win32':
        raise OSError('Windows Job Object support required')
    if not (math.isfinite(timeout) and timeout > 0):
        raise ValueError('timeout must be finite and positive')
    if not argv or not argv[0] or any(not isinstance(s, str) or '\0' in s for s in argv):
        raise ValueError('invalid argv')
    if any(not k or '=' in k or '\0' in k or '\0' in v for k, v in env.items()):
        raise ValueError('invalid environment')
    k = _kernel()
    with ExitStack() as stack:
        out = stack.enter_context(Path(log).open('xb', buffering=0))
        job = _check(k.CreateJobObjectW(None, None))
        stack.callback(k.CloseHandle, job)
        limits = _Limits()
        limits.basic.flags = 0x2000  # KILL_ON_JOB_CLOSE, no breakaway flags
        _check(k.SetInformationJobObject(job, 9, C.byref(limits), C.sizeof(limits)))
        rd, wr = os.pipe()
        stack.callback(os.close, rd)
        pi = _Process()
        try:
            try:
                _spawn(k, job, pi, argv, cwd, env, wr)
            finally:
                os.close(wr)
            deadline = time.monotonic() + timeout
            seen = logged = 0

            def pump():
                nonlocal seen, logged
                data = _chunk(rd)
                seen += len(data)
                keep = min(len(data), LOG_LIMIT - logged)
                if keep:
                    if out.write(data[:keep]) != keep:
                        raise OSError('Short delivery log write')
                    logged += keep
                return bool(data)

            timed_out = forced = False
            while True:
                had_data = pump()
                if _winapi.WaitForSingleObject(pi.process, 0) == 0:
                    break
                if time.monotonic() >= deadline:
                    timed_out = True
                    break
                if not had_data:
                    _winapi.WaitForSingleObject(pi.process, 5)
            # Job accounting can lag the root's signaled handle. Also allow a
            # normally exiting helper a short grace period, never past timeout.
            grace = min(deadline, time.monotonic() + 0.1)
            while _active(k, job) and time.monotonic() < grace:
                if not pump():
                    time.sleep(0.002)
            forced = bool(_active(k, job))
            _stop(k, job)  # Also seal and verify a naturally empty job.
            if _winapi.WaitForSingleObject(pi.process, 5000) != 0:
                raise TimeoutError('Root termination could not be verified')
            while pump():
                pass
            return dict(exit_code=_winapi.GetExitCodeProcess(pi.process), timed_out=timed_out,
                        clean=True, forced=forced, bytes_seen=seen, bytes_logged=logged,
                        truncated=seen > logged, pid=pi.pid)
        except BaseException:
            if pi.process:
                _stop(k, job)
            raise
        finally:
            if pi.thread:
                k.CloseHandle(pi.thread)
            if pi.process:
                k.CloseHandle(pi.process)
