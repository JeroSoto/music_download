"""Detección de memorias USB en tiempo real, espacio libre y expulsión segura."""

from __future__ import annotations

import ctypes
import logging
import os
import shutil
import string
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .config import IS_WINDOWS

log = logging.getLogger("crimson")

_DRIVE_REMOVABLE = 2
_DRIVE_FIXED = 3
_BUS_USB = 7
_NO_WINDOW = 0x08000000 if IS_WINDOWS else 0


# ── Windows ─────────────────────────────────────────────────────────────────────

if IS_WINDOWS:
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.GetLogicalDrives.restype = wintypes.DWORD
    _k32.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    _k32.GetDriveTypeW.restype = wintypes.UINT
    _k32.SetErrorMode.argtypes = [wintypes.UINT]
    _k32.SetErrorMode.restype = wintypes.UINT
    _k32.GetVolumeInformationW.argtypes = [
        wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR, wintypes.DWORD,
    ]
    _k32.GetVolumeInformationW.restype = wintypes.BOOL
    _k32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    _k32.CreateFileW.restype = wintypes.HANDLE
    _k32.DeviceIoControl.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID,
    ]
    _k32.DeviceIoControl.restype = wintypes.BOOL
    _k32.CloseHandle.argtypes = [wintypes.HANDLE]
    _INVALID_HANDLE = wintypes.HANDLE(-1).value
    _usb_cache: dict[tuple[str, int], bool] = {}

    def _is_usb_bus(letter: str, serial: int) -> bool:
        """Discos USB externos (SSD/HDD) se reportan como 'fijos': se consulta el bus real."""
        cache_key = (letter, serial)
        if cache_key in _usb_cache:
            return _usb_cache[cache_key]
        result = False
        handle = _k32.CreateFileW(f"\\\\.\\{letter}:", 0, 3, None, 3, 0, None)
        if handle and handle != _INVALID_HANDLE:
            try:
                query = (ctypes.c_ubyte * 12)()  # StorageDeviceProperty / PropertyStandardQuery
                buf = (ctypes.c_ubyte * 1024)()
                returned = wintypes.DWORD()
                ok = _k32.DeviceIoControl(handle, 0x2D1400, query, 12, buf, 1024, ctypes.byref(returned), None)
                if ok and returned.value >= 32:
                    result = int.from_bytes(bytes(buf[28:32]), "little") == _BUS_USB
            finally:
                _k32.CloseHandle(handle)
        _usb_cache[cache_key] = result
        return result

    def _win_drives() -> list[dict[str, Any]]:
        system = (os.environ.get("SystemDrive") or "C:")[0].upper()
        old_mode = _k32.SetErrorMode(0x0001)  # sin ventanas de "inserte un disco"
        drives = []
        try:
            mask = _k32.GetLogicalDrives()
            for i, letter in enumerate(string.ascii_uppercase):
                if not (mask >> i) & 1 or letter == system:
                    continue
                root = f"{letter}:\\"
                dtype = _k32.GetDriveTypeW(root)
                if dtype not in (_DRIVE_REMOVABLE, _DRIVE_FIXED):
                    continue
                label = ctypes.create_unicode_buffer(261)
                fs = ctypes.create_unicode_buffer(261)
                serial = wintypes.DWORD()
                if not _k32.GetVolumeInformationW(root, label, 261, ctypes.byref(serial), None, None, fs, 261):
                    continue  # lector de tarjetas vacío, etc.
                if dtype == _DRIVE_FIXED and not _is_usb_bus(letter, serial.value):
                    continue
                try:
                    usage = shutil.disk_usage(root)
                except OSError:
                    continue
                drives.append({
                    "id": letter,
                    "path": root,
                    "letter": f"{letter}:",
                    "label": label.value or ("USB" if dtype == _DRIVE_REMOVABLE else "Disco USB"),
                    "fs": fs.value,
                    "total": usage.total,
                    "free": usage.free,
                    "removable": dtype == _DRIVE_REMOVABLE,
                })
        finally:
            _k32.SetErrorMode(old_mode)
        return drives

    def _signature() -> Any:
        return _k32.GetLogicalDrives()


# ── macOS / Linux ───────────────────────────────────────────────────────────────

def _mount_roots() -> list[Path]:
    user = os.environ.get("USER") or ""
    roots = [Path("/Volumes"), Path("/media") / user, Path("/run/media") / user, Path("/media")]
    return [r for r in roots if r.is_dir()]


def _posix_drives() -> list[dict[str, Any]]:
    drives, seen = [], set()
    for root in _mount_roots():
        for mount in root.iterdir():
            try:
                if not mount.is_dir() or mount.resolve() == Path("/") or mount in seen:
                    continue
                usage = shutil.disk_usage(mount)
            except OSError:
                continue
            seen.add(mount)
            drives.append({
                "id": str(mount), "path": str(mount), "letter": "", "label": mount.name, "fs": "",
                "total": usage.total, "free": usage.free, "removable": True,
            })
    return drives


def list_drives() -> list[dict[str, Any]]:
    try:
        return _win_drives() if IS_WINDOWS else _posix_drives()
    except Exception:  # pragma: no cover
        log.exception("No se pudieron listar las unidades")
        return []


def _signature_any() -> Any:
    if IS_WINDOWS:
        return _signature()
    return tuple(sorted(str(p) for r in _mount_roots() for p in r.iterdir()))


def eject(drive_id: str) -> bool:
    """Expulsa la unidad de forma segura (Windows). Devuelve True si desapareció."""
    if not IS_WINDOWS:
        return False
    letter = (drive_id or "")[:1].upper()
    if letter not in string.ascii_uppercase:
        return False
    script = (
        "$s=New-Object -ComObject Shell.Application;"
        f"$d=$s.Namespace(17).ParseName('{letter}:');"
        "if($d){$d.InvokeVerb('Eject')}"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        timeout=20, creationflags=_NO_WINDOW, capture_output=True, check=False,
    )
    for _ in range(16):
        if not (_signature() >> (ord(letter) - 65)) & 1:
            return True
        time.sleep(0.25)
    return False


class DriveWatcher(threading.Thread):
    """Vigila (de forma muy barata) si se conecta o desconecta una unidad."""

    def __init__(self, on_change: Callable[[list[dict[str, Any]]], None], interval: float = 1.5):
        super().__init__(name="drive-watcher", daemon=True)
        self.on_change = on_change
        self.interval = interval
        self.current: list[dict[str, Any]] = list_drives()
        self._poke = threading.Event()
        self._stop = threading.Event()

    def poke(self) -> None:
        """Fuerza una relectura (p. ej. para refrescar el espacio libre)."""
        self._poke.set()

    def stop(self) -> None:
        self._stop.set()
        self._poke.set()

    def run(self) -> None:
        last = _signature_any()
        settle = 0  # una USB recién conectada tarda un instante en montar su volumen
        while not self._stop.is_set():
            self._poke.wait(self.interval)
            if self._stop.is_set():
                break
            forced = self._poke.is_set()
            self._poke.clear()
            try:
                sig = _signature_any()
            except OSError:
                continue
            if sig != last:
                settle = 3
            elif settle:
                settle -= 1
            elif not forced:
                continue
            last = sig
            drives = list_drives()
            if drives != self.current:
                self.current = drives
                self.on_change(drives)
