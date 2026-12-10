"""Descarga y conversión de una pista con yt-dlp + ffmpeg.

Optimizaciones clave:
- Todo se descarga y convierte en una carpeta temporal del disco local y al final se mueve
  al destino: escribir y convertir directamente sobre una USB es muchísimo más lento.
- MP4 prioriza H.264 + AAC, el formato que leen autos, TVs y reproductores viejos.
- MP3 con etiquetas ID3v2.3 + ID3v1 y portada JPEG cuadrada de 600 px (compatibilidad máxima).
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yt_dlp
from yt_dlp.postprocessor.common import PostProcessor
from yt_dlp.utils import DownloadCancelled

from . import __app_name__, config, engine, naming

if TYPE_CHECKING:
    from .jobs import Job


class Cancelled(DownloadCancelled):
    msg = "Descarga cancelada"


class AlreadyThere(DownloadCancelled):
    msg = "El archivo ya existe"


_STAGES = {
    "ThumbnailsConvertor": "Preparando portada",
    "ExtractAudio": "Convirtiendo a MP3",
    "Merger": "Uniendo audio y video",
    "Metadata": "Escribiendo etiquetas",
    "EmbedThumbnail": "Añadiendo portada",
    "MoveFiles": "Guardando en el destino",
    "MoveFilesAfterDownload": "Guardando en el destino",
}

_COVER_FILTER = "crop='min(iw,ih)':'min(iw,ih)',scale=600:600"
_ID3 = ["-id3v2_version", "3", "-write_id3v1", "1"]


class NamingPP(PostProcessor):
    """Antes de descargar: decide nombre y etiquetas, y salta si el archivo ya existe."""

    def __init__(self, job: Job, downloader=None):
        super().__init__(downloader)
        self.job = job

    def run(self, info: dict[str, Any]):
        job, opts = self.job, self.job.opts
        artists = info.get("artists") or []
        meta = naming.describe(
            info.get("title") or job.title,
            info.get("channel") or info.get("uploader") or job.channel,
            artist=info.get("artist") or (", ".join(artists) if artists else None),
            track=info.get("track"),
            clean=opts.get("clean", True),
        )
        stem = naming.build_stem(meta, job.index, ascii_only=opts.get("ascii", False))
        info["crimson_name"] = stem
        info["title"] = meta.track
        info["track"] = meta.track
        if meta.artist:
            info["artist"] = meta.artist
            info["artists"] = [meta.artist]
        info["album"] = job.playlist or opts.get("folder") or __app_name__
        if job.index:
            info["track_number"] = job.index
        for noisy in ("description", "synopsis", "comment"):
            info.pop(noisy, None)  # etiquetas gigantes que algunos autoestéreos no toleran

        final = Path(job.dest_dir) / f"{stem}.{job.fmt}"
        job.update(
            title=f"{meta.artist} - {meta.track}" if meta.named and meta.artist else meta.track,
            channel=info.get("channel") or info.get("uploader") or job.channel,
            duration=info.get("duration") or job.duration,
            filepath=str(final),
        )
        if final.exists():
            raise AlreadyThere()
        return [], info


class PartsPP(PostProcessor):
    """Tras elegir formato: cuántas partes se bajan (video + audio = 2) para un % real."""

    def __init__(self, job: Job, downloader=None):
        super().__init__(downloader)
        self.job = job

    def run(self, info: dict[str, Any]):
        self.job.parts = len(info.get("requested_formats") or ()) or 1
        self.job.update(status="downloading", stage="Descargando")
        return [], info


def _progress_hook(job: Job):
    state = {"part": 0}

    def hook(d: dict[str, Any]) -> None:
        if job.cancel_event.is_set():
            raise Cancelled()
        status = d.get("status")
        parts = max(job.parts, 1)
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            frac = min(done / total, 1.0) if total else 0.0
            job.update(
                status="downloading",
                stage="Descargando",
                progress=round(min((state["part"] + frac) / parts, 0.999), 4),
                speed=d.get("speed"),
                eta=d.get("eta"),
            )
        elif status == "finished":
            state["part"] += 1
            if state["part"] >= parts:
                job.update(progress=1.0, speed=None, eta=None)

    return hook


def _pp_hook(job: Job):
    def hook(d: dict[str, Any]) -> None:
        if d.get("status") != "started":
            return
        if job.cancel_event.is_set():
            raise Cancelled()
        stage = _STAGES.get(d.get("postprocessor") or "")
        if stage:
            job.update(status="processing", stage=stage)

    return hook


def build_options(job: Job, tmp: Path) -> dict[str, Any]:
    o = job.opts
    cover = bool(o.get("cover", True))
    pps: list[dict[str, Any]] = []
    ppa: dict[str, list[str]] = {}

    opts = engine.base_options() | {
        "noplaylist": True,
        "overwrites": False,
        "continuedl": True,
        "outtmpl": {"default": "%(crimson_name)s.%(ext)s"},
        "paths": {"home": job.dest_dir, "temp": str(tmp)},
        "retries": 6,
        "fragment_retries": 6,
        "file_access_retries": 5,
        "socket_timeout": 20,
        "concurrent_fragment_downloads": 4,
        "windowsfilenames": True,
        "trim_file_name": 150,
        "updatetime": False,  # fecha del archivo = hoy (los autos suelen ordenar por fecha)
        "writethumbnail": cover,
        "final_ext": job.fmt,
        "progress_hooks": [_progress_hook(job)],
        "postprocessor_hooks": [_pp_hook(job)],
    }

    if cover:
        pps.append({"key": "FFmpegThumbnailsConvertor", "format": "jpg", "when": "before_dl"})

    if job.fmt == "mp3":
        opts["format"] = "bestaudio/best"
        pps.append({
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": job.quality,
        })
        ppa["extractaudio+ffmpeg_o"] = list(_ID3)
        ppa["metadata+ffmpeg_o"] = list(_ID3)
        if cover:
            ppa["thumbnailsconvertor+ffmpeg_o"] = ["-vf", _COVER_FILTER, "-q:v", "3"]
    else:
        opts["format"] = "bv*+ba/b"
        opts["format_sort"] = ["vcodec:h264", f"res:{job.quality}", "acodec:aac", "ext:mp4:m4a"]
        opts["merge_output_format"] = "mp4"

    pps.append({"key": "FFmpegMetadata", "add_metadata": True, "add_chapters": False})
    if cover:
        pps.append({"key": "EmbedThumbnail", "already_have_thumbnail": False})

    opts["postprocessors"] = pps
    opts["postprocessor_args"] = ppa
    return opts


def run(job: Job) -> None:
    """Ejecuta la descarga de un trabajo. Actualiza `job` y lanza excepciones si falla."""
    tmp = config.TMP_DIR / job.id
    tmp.mkdir(parents=True, exist_ok=True)
    Path(job.dest_dir).mkdir(parents=True, exist_ok=True)
    try:
        with yt_dlp.YoutubeDL(build_options(job, tmp)) as ydl:
            ydl.add_post_processor(NamingPP(job), when="pre_process")
            ydl.add_post_processor(PartsPP(job), when="before_dl")
            info = ydl.extract_info(job.url, download=True)
        if not info:
            raise RuntimeError("No se obtuvo información del video.")
        downloads = info.get("requested_downloads") or [{}]
        path = downloads[-1].get("filepath") or info.get("filepath") or job.filepath
        size = os.path.getsize(path) if path and os.path.exists(path) else None
        job.update(status="done", stage="Listo", progress=1.0, filepath=path, size=size, speed=None, eta=None)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
