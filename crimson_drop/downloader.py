"""Descarga, conversión y copia al destino de UNA pista (corre dentro de un proceso trabajador).

Decisiones clave:
- Todo se descarga y convierte en una carpeta temporal del disco local; al final se copia al
  destino por bloques, con progreso real, y se escribe como `.part` hasta el último byte: una
  USB nunca queda con un MP3 a medias aunque la desconectes o se corte la luz.
- MP4 prioriza H.264 + AAC, el formato que leen autos, TVs y reproductores viejos.
- MP3 con etiquetas ID3v2.3 + ID3v1 y portada JPEG cuadrada de 600 px (compatibilidad máxima).
- Si el video ya no existe en YouTube, busca la misma canción en otro video.
"""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Any, Callable

import yt_dlp
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.utils import DownloadCancelled

from . import __app_name__, engine, naming

Send = Callable[..., None]

_CHUNK = 1024 * 1024
_FAT32_LIMIT = 4 * 1024 ** 3 - 1


class AlreadyThere(DownloadCancelled):
    msg = "El archivo ya existe"


class Mismatch(DownloadCancelled):
    msg = "La otra versión no coincide con la original"


class Failure(Exception):
    """Fallo ya explicado para el usuario, con su tipo (ver engine.classify)."""

    def __init__(self, message: str, kind: str = "fatal") -> None:
        super().__init__(message)
        self.message = message
        self.kind = kind


_STAGES = {
    "ThumbnailsConvertor": "Preparando portada",
    "ExtractAudio": "Convirtiendo a MP3",
    "Merger": "Uniendo audio y video",
    "Metadata": "Escribiendo etiquetas",
    "EmbedThumbnail": "Añadiendo portada",
}

_COVER_FILTER = "crop='min(iw,ih)':'min(iw,ih)',scale=600:600"
_ID3 = ["-id3v2_version", "3", "-write_id3v1", "1"]


class Track:
    """Lo que el proceso trabajador sabe de su pista; `update` avisa al servidor."""

    _STATE_KEYS = frozenset({"status", "stage", "title", "error", "note"})

    def __init__(self, spec: dict[str, Any], send: Send) -> None:
        self.id: str = spec["id"]
        self.url: str = spec["url"]
        self.title: str = spec.get("title") or ""
        self.channel: str = spec.get("channel") or ""
        self.duration: float | None = spec.get("duration")
        self.fmt: str = spec.get("fmt") or "mp3"
        self.quality: str = str(spec.get("quality") or "192")
        self.dest_dir: str = spec["dest_dir"]
        self.opts: dict[str, Any] = spec.get("opts") or {}
        self.playlist: str | None = spec.get("playlist")
        self.index: int | None = spec.get("index")
        self.usb: bool = bool(spec.get("usb"))
        self.tmp = Path(spec["tmp"])
        self.filepath: str | None = None
        self.parts = 1
        self._send = send
        self._pending: dict[str, Any] = {}
        self._last = 0.0

    def update(self, force: bool = False, **changes: Any) -> None:
        self._pending.update(changes)
        now = time.monotonic()
        # El progreso sale como mucho ~5 veces por segundo; los cambios de estado, al instante.
        if not (force or self._STATE_KEYS & changes.keys()) and now - self._last < 0.2:
            return
        self._last = now
        payload, self._pending = self._pending, {}
        self._send("update", **payload)


# ── Postprocesadores propios ────────────────────────────────────────────────────

class NamingPP(PostProcessor):
    """Antes de descargar: decide nombre y etiquetas, y salta si el archivo ya existe."""

    def __init__(self, track: Track, expect_duration: float | None = None, downloader=None):
        super().__init__(downloader)
        self.track = track
        self.expect = expect_duration

    def run(self, info: dict[str, Any]):
        track, opts = self.track, self.track.opts
        duration = info.get("duration")
        if self.expect and duration and abs(duration - self.expect) > max(20, self.expect * 0.15):
            raise Mismatch()  # otra versión con duración muy distinta: probablemente otra canción

        artists = info.get("artists") or []
        meta = naming.describe(
            info.get("title") or track.title,
            info.get("channel") or info.get("uploader") or track.channel,
            artist=info.get("artist") or (", ".join(artists) if artists else None),
            track=info.get("track"),
            clean=opts.get("clean", True),
        )
        stem = naming.build_stem(meta, track.index, ascii_only=opts.get("ascii", False))
        info["crimson_name"] = stem
        info["title"] = meta.track
        info["track"] = meta.track
        if meta.artist:
            info["artist"] = meta.artist
            info["artists"] = [meta.artist]
        info["album"] = track.playlist or opts.get("folder") or __app_name__
        if track.index:
            info["track_number"] = track.index
        for noisy in ("description", "synopsis", "comment"):
            info.pop(noisy, None)  # etiquetas gigantes que algunos autoestéreos no toleran

        final = Path(track.dest_dir) / f"{stem}.{track.fmt}"
        track.filepath = str(final)
        track.update(
            title=f"{meta.artist} - {meta.track}" if meta.named and meta.artist else meta.track,
            channel=info.get("channel") or info.get("uploader") or track.channel,
            duration=duration or track.duration,
            filepath=str(final),
        )
        if final.exists():
            raise AlreadyThere()
        return [], info


class PartsPP(PostProcessor):
    """Tras elegir formato: cuántas partes se bajan (video + audio = 2) para un % real."""

    def __init__(self, track: Track, downloader=None):
        super().__init__(downloader)
        self.track = track

    def run(self, info: dict[str, Any]):
        self.track.parts = len(info.get("requested_formats") or ()) or 1
        self.track.update(status="downloading", stage="Descargando", progress=0.0)
        return [], info


def _progress_hook(track: Track):
    state = {"part": 0, "base": 0}

    def hook(d: dict[str, Any]) -> None:
        status = d.get("status")
        parts = max(track.parts, 1)
        done = d.get("downloaded_bytes") or 0
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            frac = min(done / total, 1.0) if total else 0.0
            track.update(
                status="downloading",
                stage="Descargando",
                progress=round(min((state["part"] + frac) / parts, 0.999), 4),
                speed=d.get("speed"),
                eta=d.get("eta"),
                bytes=state["base"] + done,  # el vigilante del servidor mira que esto avance
            )
        elif status == "finished":
            state["part"] += 1
            state["base"] += done
            if state["part"] >= parts:
                track.update(progress=1.0, speed=None, eta=None, bytes=state["base"])

    return hook


def _pp_hook(track: Track):
    def hook(d: dict[str, Any]) -> None:
        if d.get("status") != "started":
            return
        stage = _STAGES.get(d.get("postprocessor") or "")
        if stage:
            track.update(status="processing", stage=stage, speed=None, eta=None)

    return hook


def build_options(track: Track, work: Path, out: Path) -> dict[str, Any]:
    o = track.opts
    cover = bool(o.get("cover", True))
    pps: list[dict[str, Any]] = []
    ppa: dict[str, list[str]] = {}

    opts = engine.base_options() | {
        "noplaylist": True,
        "overwrites": True,
        "continuedl": False,
        "outtmpl": {"default": "%(crimson_name)s.%(ext)s"},
        "paths": {"home": str(out), "temp": str(work)},
        "retries": 5,
        "fragment_retries": 5,
        "file_access_retries": 3,
        "socket_timeout": 20,
        "concurrent_fragment_downloads": 4,
        "windowsfilenames": True,
        "trim_file_name": 150,
        "updatetime": False,  # fecha del archivo = hoy (los autos suelen ordenar por fecha)
        "writethumbnail": cover,
        "final_ext": track.fmt,
        "progress_hooks": [_progress_hook(track)],
        "postprocessor_hooks": [_pp_hook(track)],
    }

    if cover:
        pps.append({"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"})

    if track.fmt == "mp3":
        opts["format"] = "bestaudio/best"
        pps.append({
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": track.quality,
        })
        ppa["extractaudio+ffmpeg_o"] = list(_ID3)
        ppa["metadata+ffmpeg_o"] = list(_ID3)
        if cover:
            ppa["thumbnailsconvertor+ffmpeg_o"] = ["-vf", _COVER_FILTER, "-q:v", "3"]
    else:
        opts["format"] = "bv*+ba/b"
        opts["format_sort"] = ["vcodec:h264", f"res:{track.quality}", "acodec:aac", "ext:mp4:m4a"]
        opts["merge_output_format"] = "mp4"

    pps.append({"key": "FFmpegMetadata", "add_metadata": True, "add_chapters": False})
    if cover:
        pps.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})

    opts["postprocessors"] = pps
    opts["postprocessor_args"] = ppa
    return opts


# ── Copia segura al destino ─────────────────────────────────────────────────────

def _fat32(path: Path) -> bool:
    if os.name != "nt":
        return False
    import ctypes

    fs = ctypes.create_unicode_buffer(32)
    root = Path(path.anchor or path).as_posix().replace("/", "\\")
    ok = ctypes.windll.kernel32.GetVolumeInformationW(root, None, 0, None, None, None, fs, len(fs))
    return bool(ok) and fs.value.upper() in ("FAT32", "FAT")


def _same_device(src: Path, folder: Path) -> bool:
    try:
        return src.stat().st_dev == folder.stat().st_dev
    except OSError:
        return False


def transfer(src: Path, dest: Path, track: Track) -> int:
    """Copia `src` a `dest` con progreso; escribe `dest.part` y solo al final lo renombra."""
    size = src.stat().st_size
    dest.parent.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(dest.parent).free
    if free < size + 2 * 1024 * 1024:
        missing = (size - free) / 1024 / 1024
        raise Failure(f"No queda espacio en el destino: faltan {max(missing, 1):.0f} MB.")
    if size > _FAT32_LIMIT and _fat32(dest):
        raise Failure("El archivo pesa más de 4 GB y la USB está en FAT32: formatéala en exFAT.")

    label = "Copiando a la USB" if track.usb else "Guardando en el destino"
    track.update(force=True, status="saving", stage=label, progress=0.0, speed=None, eta=None, bytes=0)
    part = dest.with_name(dest.name + ".part")
    try:
        if _same_device(src, dest.parent):
            os.replace(src, part)  # mismo disco: mover es instantáneo
        else:
            copied = 0
            started = time.monotonic()
            with src.open("rb") as fin, part.open("wb") as fout:
                while chunk := fin.read(_CHUNK):
                    fout.write(chunk)
                    copied += len(chunk)
                    elapsed = max(time.monotonic() - started, 1e-3)
                    speed = copied / elapsed
                    track.update(
                        progress=round(copied / size, 4) if size else 1.0,
                        speed=speed,
                        eta=int((size - copied) / speed) if speed else None,
                        bytes=copied,
                    )
                fout.flush()
                track.update(force=True, stage="Terminando de escribir" if track.usb else label,
                             progress=1.0, speed=None, eta=None)
                os.fsync(fout.fileno())  # que los datos estén de verdad en la USB antes de decir "Listo"
        os.replace(part, dest)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return dest.stat().st_size


# ── Una descarga completa ───────────────────────────────────────────────────────

def _download(track: Track, url: str, expect_duration: float | None = None) -> dict[str, Any]:
    shutil.rmtree(track.tmp, ignore_errors=True)
    work, out = track.tmp / "work", track.tmp / "out"
    work.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    try:
        with yt_dlp.YoutubeDL(build_options(track, work, out)) as ydl:
            ydl.add_post_processor(NamingPP(track, expect_duration), when="pre_process")
            ydl.add_post_processor(PartsPP(track), when="before_dl")
            info = ydl.extract_info(url, download=True)
        if not info:
            raise Failure("No se obtuvo información del video.")
        downloads = info.get("requested_downloads") or [{}]
        produced = Path(downloads[-1].get("filepath") or "")
        if not produced.is_file():
            candidates = sorted(out.glob(f"*.{track.fmt}"), key=lambda p: p.stat().st_size, reverse=True)
            if not candidates:
                raise Failure("La conversión no produjo ningún archivo.")
            produced = candidates[0]
        dest = Path(track.dest_dir) / produced.name
        size = transfer(produced, dest, track)
        return {"filepath": str(dest), "size": size, "existed": False}
    except AlreadyThere:
        return {"filepath": track.filepath, "size": None, "existed": True}
    finally:
        shutil.rmtree(track.tmp, ignore_errors=True)


def _video_id(url: str) -> str | None:
    is_yt, vid, _ = engine.parse_youtube(url)
    return vid if is_yt else None


def run(spec: dict[str, Any], send: Send) -> dict[str, Any]:
    """Descarga la pista descrita en `spec`. Devuelve {filepath, size, existed, note}."""
    track = Track(spec, send)
    try:
        return _download(track, track.url)
    except (Failure, Mismatch):
        raise
    except Exception as exc:  # noqa: BLE001
        if engine.classify(exc) != "unavailable" or not track.opts.get("substitute", True):
            raise
        original = exc

    # El video original ya no existe (o está bloqueado): busca la misma canción en otro.
    track.update(force=True, status="fetching", stage="Buscando otra versión disponible",
                 progress=0.0, speed=None, eta=None)
    try:
        candidates = engine.find_alternatives(track.title, track.channel, exclude=_video_id(track.url))
    except Exception:  # noqa: BLE001
        candidates = []
    for number, candidate in enumerate(candidates, 1):
        track.update(force=True, status="fetching", stage=f"Probando otra versión ({number}/{len(candidates)})")
        try:
            result = _download(track, candidate["url"], expect_duration=track.duration)
        except Mismatch:
            continue
        except Failure:
            raise
        except Exception as exc:  # noqa: BLE001
            if engine.classify(exc) in ("unavailable", "fatal"):
                continue
            raise
        result["note"] = f"El video original ya no existe; se usó: {candidate['title']}" + (
            f" ({candidate['channel']})" if candidate.get("channel") else "")
        return result
    raise Failure(f"{engine.friendly_error(original)} Tampoco encontré otra versión.", "unavailable")
