"""Rutas, detección de ffmpeg y del runtime de JavaScript que necesita yt-dlp."""

from __future__ import annotations

import logging
import os
import shutil
import sys
import threading
from functools import lru_cache
from pathlib import Path

log = logging.getLogger("crimson")

PKG_DIR = Path(__file__).resolve().parent
ROOT_DIR = PKG_DIR.parent
STATIC_DIR = PKG_DIR / "static"
DATA_DIR = ROOT_DIR / ".cache"
TMP_DIR = DATA_DIR / "tmp"
ZIP_DIR = DATA_DIR / "zips"
BIN_DIR = DATA_DIR / "bin"
LOG_FILE = DATA_DIR / "crimson-drop.log"
WINDOW_FILE = DATA_DIR / "window.json"

DEFAULT_PORT = 8765
IS_WINDOWS = os.name == "nt"


def ensure_dirs() -> None:
    for d in (DATA_DIR, TMP_DIR, ZIP_DIR, BIN_DIR):
        d.mkdir(parents=True, exist_ok=True)


def default_music_dir() -> Path:
    """Carpeta base local (la subcarpeta 'Crimson Drop' se añade desde los ajustes)."""
    home = Path.home()
    for cand in (home / "Music", home / "Música", home / "OneDrive" / "Music", home / "OneDrive" / "Música"):
        if cand.is_dir():
            return cand
    return home


_ffmpeg_lock = threading.Lock()


def ffmpeg_location() -> str | None:
    with _ffmpeg_lock:  # varias descargas pueden pedirlo a la vez la primera vez
        return _ffmpeg_location()


@lru_cache(maxsize=1)
def _ffmpeg_location() -> str | None:
    """Devuelve la carpeta donde está ffmpeg, o None si no hay ffmpeg disponible.

    Orden: ./bin del proyecto → PATH del sistema → binario de imageio-ffmpeg (pip).
    El binario de imageio tiene un nombre raro (ffmpeg-win-x86_64-v9.exe), así que se
    enlaza como .cache/bin/ffmpeg(.exe) para que yt-dlp lo reconozca sin trucos.
    """
    exe = "ffmpeg.exe" if IS_WINDOWS else "ffmpeg"

    local = ROOT_DIR / "bin" / exe
    if local.is_file():
        return str(local.parent)

    on_path = shutil.which("ffmpeg")
    if on_path:
        return str(Path(on_path).parent)

    try:
        import imageio_ffmpeg  # type: ignore

        src = Path(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception as exc:  # pragma: no cover - depende del entorno
        log.warning("ffmpeg no disponible: %s", exc)
        return None

    ensure_dirs()
    dst = BIN_DIR / exe

    def ready() -> bool:
        return dst.is_file() and dst.stat().st_size == src.stat().st_size

    if ready():
        return str(BIN_DIR)
    # Varios procesos (servidor y trabajadores) pueden llegar aquí a la vez: cada uno prepara
    # su copia con nombre propio y la coloca de forma atómica; si otro ganó, se usa la suya.
    tmp = BIN_DIR / f".{exe}.{os.getpid()}.tmp"
    try:
        tmp.unlink(missing_ok=True)
        try:
            os.link(src, tmp)  # enlace duro: instantáneo y sin ocupar espacio extra
        except OSError:
            shutil.copy2(src, tmp)
        try:
            os.replace(tmp, dst)
        except OSError:
            if not ready():
                raise
        return str(BIN_DIR)
    except OSError as exc:  # pragma: no cover
        if ready():
            return str(BIN_DIR)
        log.warning("No se pudo preparar ffmpeg: %s", exc)
        return None
    finally:
        tmp.unlink(missing_ok=True)


@lru_cache(maxsize=1)
def js_runtimes() -> dict[str, dict[str, str]]:
    """YouTube exige un runtime JS (Deno o Node) para resolver sus desafíos de firma."""
    found: dict[str, dict[str, str]] = {}
    for name in ("deno", "node", "bun"):
        path = shutil.which(name)
        if path:
            found[name] = {"path": path}
    return found


def python_version() -> str:
    return ".".join(map(str, sys.version_info[:3]))
