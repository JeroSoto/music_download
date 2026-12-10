"""Procesos hijos que nunca pueden colgar la app.

Cada descarga corre en su propio proceso de Python. En Windows ese proceso va dentro de un
"Job Object": al cancelar (o si deja de avanzar) se termina el trabajo entero de un golpe,
con ffmpeg y node incluidos, y si la app se cierra de forma inesperada Windows los mata
igual, así no quedan procesos huérfanos bloqueando archivos de la USB.
"""

from __future__ import annotations

import ctypes
import logging
import os
import signal
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path

from . import config

log = logging.getLogger("crimson")

NO_WINDOW = 0x08000000 if config.IS_WINDOWS else 0


def python_exe() -> str:
    """El intérprete para los hijos: python.exe aunque la app corra con pythonw.exe."""
    exe = Path(sys.executable)
    if config.IS_WINDOWS and exe.name.lower() == "pythonw.exe":
        console = exe.with_name("python.exe")
        if console.is_file():
            return str(console)
    return str(exe)


# ── Job Objects (Windows) ───────────────────────────────────────────────────────

if config.IS_WINDOWS:
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )]

    class _BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimits),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _k32.CreateJobObjectW.restype = wintypes.HANDLE
    _k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _k32.SetInformationJobObject.restype = wintypes.BOOL
    _k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _k32.AssignProcessToJobObject.restype = wintypes.BOOL
    _k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _k32.TerminateJobObject.restype = wintypes.BOOL
    _k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]

    _KILL_ON_JOB_CLOSE = 0x2000
    _EXTENDED_LIMIT_INFORMATION = 9

    def _job_for(proc: subprocess.Popen) -> int | None:
        job = _k32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = _ExtendedLimits()
        info.BasicLimitInformation.LimitFlags = _KILL_ON_JOB_CLOSE
        ok = _k32.SetInformationJobObject(job, _EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info))
        if ok and _k32.AssignProcessToJobObject(job, int(proc._handle)):  # type: ignore[attr-defined]
            return job
        _k32.CloseHandle(job)
        return None


class Worker:
    """Un proceso hijo con tuberías stdin/stdout y su árbol de procesos atado a él."""

    def __init__(self, args: list[str], cwd: Path | None = None) -> None:
        kwargs: dict = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.PIPE,
            "cwd": str(cwd) if cwd else None,
        }
        if config.IS_WINDOWS:
            kwargs["creationflags"] = NO_WINDOW
        else:
            kwargs["start_new_session"] = True
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        kwargs["env"] = env
        self.proc = subprocess.Popen(args, **kwargs)  # noqa: S603
        self.tag = f"pid {self.proc.pid}"
        self.stderr_tail: deque[str] = deque(maxlen=30)
        self._job = _job_for(self.proc) if config.IS_WINDOWS else None
        self._closed = False
        threading.Thread(target=self._drain_stderr, name=f"stderr-{self.proc.pid}", daemon=True).start()

    @property
    def alive(self) -> bool:
        return self.proc.poll() is None

    def _drain_stderr(self) -> None:
        # Hay que vaciar stderr siempre: si la tubería se llena, el hijo se bloquearía.
        stream = self.proc.stderr
        if stream is None:
            return
        try:
            for raw in stream:
                line = raw.decode("utf-8", "replace").rstrip()
                if line:
                    self.stderr_tail.append(line)
                    log.info("[%s] %s", self.tag, line)
        except (OSError, ValueError):
            pass
        finally:
            stream.close()

    def kill(self) -> None:
        """Termina el proceso y todo lo que haya lanzado (ffmpeg, node...). Es inmediato."""
        if self._closed:
            return
        try:
            if self._job:
                _k32.TerminateJobObject(self._job, 1)
            elif config.IS_WINDOWS:
                subprocess.run(  # noqa: S603, S607
                    ["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                    capture_output=True, timeout=10, creationflags=NO_WINDOW, check=False,
                )
            else:
                os.killpg(self.proc.pid, signal.SIGKILL)
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            self.proc.kill()
        except OSError:
            pass

    def close(self) -> None:
        """Libera recursos. Si quedó algún nieto vivo, el Job Object lo cierra con él."""
        if self._closed:
            return
        if self.alive:
            self.kill()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        self._closed = True
        if self._job:
            _k32.CloseHandle(self._job)
            self._job = None
        for stream in (self.proc.stdin, self.proc.stdout):
            try:
                if stream:
                    stream.close()
            except OSError:
                pass
