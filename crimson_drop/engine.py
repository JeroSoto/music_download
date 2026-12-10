"""Consulta de información: resolver enlaces, buscar en YouTube y traducir errores.

yt-dlp se importa de forma diferida (tarda ~1 s) para que la interfaz abra al instante;
`warmup()` lo precarga en segundo plano apenas arranca el servidor.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.parse
import urllib.request
from collections import OrderedDict
from typing import Any

from . import config

log = logging.getLogger("crimson")

_import_lock = threading.Lock()
_ytdlp: Any = None
_ready = threading.Event()

_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_LIST_ID = re.compile(r"^[A-Za-z0-9_-]{2,64}$")
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_MAX_PLAYLIST = 500


class ApiError(Exception):
    """Error con un mensaje listo para mostrarse al usuario."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status


class _Logger:
    """Silencia la salida de yt-dlp (en pythonw no hay consola) y la manda al log."""

    def debug(self, msg: str) -> None:
        pass

    info = debug

    def warning(self, msg: str) -> None:
        log.debug("yt-dlp: %s", msg)

    def error(self, msg: str) -> None:
        log.info("yt-dlp: %s", msg)


LOGGER = _Logger()


# ── Carga del motor ─────────────────────────────────────────────────────────────

def ytdlp():
    global _ytdlp
    if _ytdlp is None:
        with _import_lock:
            if _ytdlp is None:
                import yt_dlp  # noqa: WPS433 (import diferido a propósito)

                _ytdlp = yt_dlp
                _ready.set()
    return _ytdlp


def warmup() -> None:
    started = time.perf_counter()
    try:
        ytdlp()
        config.ffmpeg_location()
        config.js_runtimes()
    except Exception:  # pragma: no cover
        log.exception("No se pudo precargar yt-dlp")
    log.info("Motor listo en %.2fs", time.perf_counter() - started)


def status() -> dict[str, Any]:
    ready = _ready.is_set()
    version = None
    if ready:
        try:
            version = _ytdlp.version.__version__
        except Exception:  # pragma: no cover
            version = "?"
    return {
        "ready": ready,
        "ytdlp": version,
        "ffmpeg": bool(config.ffmpeg_location()) if ready else None,
        "js": list(config.js_runtimes()) if ready else [],
        "python": config.python_version(),
    }


def base_options() -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": LOGGER,
        "socket_timeout": 15,
        "extractor_retries": 2,
    }
    ffmpeg = config.ffmpeg_location()
    if ffmpeg:
        opts["ffmpeg_location"] = ffmpeg
    js = config.js_runtimes()
    if js:
        opts["js_runtimes"] = js
    return opts


# ── Utilidades de URL ───────────────────────────────────────────────────────────

def parse_youtube(url: str) -> tuple[bool, str | None, str | None]:
    """Devuelve (es_youtube, video_id, playlist_id)."""
    try:
        parsed = urllib.parse.urlparse(url.strip())
    except ValueError:
        return False, None, None
    host = (parsed.hostname or "").lower()
    for prefix in ("www.", "m.", "music."):
        host = host.removeprefix(prefix)

    vid = lid = None
    if host == "youtu.be":
        vid = parsed.path.strip("/").split("/")[0]
        lid = (urllib.parse.parse_qs(parsed.query).get("list") or [None])[0]
    elif host in ("youtube.com", "youtube-nocookie.com"):
        qs = urllib.parse.parse_qs(parsed.query)
        vid = (qs.get("v") or [None])[0]
        lid = (qs.get("list") or [None])[0]
        parts = [p for p in parsed.path.split("/") if p]
        if not vid and len(parts) >= 2 and parts[0] in ("shorts", "live", "embed", "v", "e"):
            vid = parts[1]
    else:
        return False, None, None

    if vid and not _YT_ID.match(vid):
        vid = None
    if lid and not _LIST_ID.match(lid):
        lid = None
    return True, vid, lid


def watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def yt_thumb(video_id: str) -> str:
    return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"


def _best_thumb(entry: dict[str, Any]) -> str | None:
    thumbs = [t for t in entry.get("thumbnails") or [] if t.get("url")]
    if thumbs:
        sized = [t for t in thumbs if (t.get("width") or 0) >= 240]
        pick = min(sized, key=lambda t: t.get("width") or 0) if sized else thumbs[-1]
        return pick["url"]
    return entry.get("thumbnail")


def _entry(raw: dict[str, Any], playlist: str | None = None) -> dict[str, Any] | None:
    title = raw.get("title") or ""
    if title in ("[Deleted video]", "[Private video]", "[Video eliminado]", "[Video privado]"):
        return None
    ie = (raw.get("ie_key") or raw.get("extractor_key") or "").lower()
    vid = raw.get("id")
    is_yt = ie.startswith("youtube") and vid and _YT_ID.match(str(vid))
    if is_yt:
        key, url, thumb = f"yt:{vid}", watch_url(vid), yt_thumb(vid)
    else:
        url = raw.get("webpage_url") or raw.get("original_url") or raw.get("url")
        if not url:
            return None
        key, thumb = f"url:{url}", _best_thumb(raw)
    return {
        "key": key,
        "url": url,
        "title": title or url,
        "channel": raw.get("channel") or raw.get("uploader") or raw.get("playlist_uploader") or "",
        "duration": raw.get("duration"),
        "thumb": thumb,
        "views": raw.get("view_count"),
        "playlist": playlist,
    }


# ── Resolver enlaces ────────────────────────────────────────────────────────────

def _oembed(video_id: str) -> dict[str, Any]:
    target = urllib.parse.quote(watch_url(video_id), safe="")
    req = urllib.request.Request(
        f"https://www.youtube.com/oembed?format=json&url={target}",
        headers={"User-Agent": "Mozilla/5.0 CrimsonDrop", "Accept-Language": "es,en;q=0.8"},
    )
    with urllib.request.urlopen(req, timeout=6) as resp:
        data = json.load(resp)
    return {
        "key": f"yt:{video_id}",
        "url": watch_url(video_id),
        "title": data.get("title") or video_id,
        "channel": data.get("author_name") or "",
        "duration": None,
        "thumb": yt_thumb(video_id),
        "views": None,
        "playlist": None,
    }


def _flat_extract(url: str, limit: int = _MAX_PLAYLIST) -> dict[str, Any]:
    opts = base_options() | {
        "extract_flat": "in_playlist",
        "skip_download": True,
        "playlistend": limit,
        "noplaylist": False,
    }
    try:
        with ytdlp().YoutubeDL(opts) as ydl:
            return ydl.sanitize_info(ydl.extract_info(url, download=False))
    except Exception as exc:
        raise ApiError(friendly_error(exc)) from exc


def _playlist_payload(info: dict[str, Any]) -> dict[str, Any]:
    entries = list(info.get("entries") or [])
    # Un canal devuelve sus pestañas (Videos, Shorts...) como sub-listas: entramos a la primera.
    if entries and all(e.get("_type") == "url" and "tab" in (e.get("ie_key") or "").lower() for e in entries):
        info = _flat_extract(entries[0]["url"])
        entries = list(info.get("entries") or [])
    title = info.get("title") or "Playlist"
    items = [e for e in (_entry(raw, title) for raw in entries) if e]
    if not items:
        raise ApiError("La playlist está vacía o es privada.")
    return {
        "kind": "playlist",
        "title": title,
        "channel": info.get("channel") or info.get("uploader") or "",
        "entries": items,
    }


def resolve(url: str, playlist: bool = False) -> dict[str, Any]:
    """Convierte un enlace en entradas. Con `playlist=True` abre la lista/mix aunque el
    enlace apunte a un video concreto (watch?v=...&list=...)."""
    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.IGNORECASE):
        raise ApiError("Eso no parece un enlace. Pega una URL que empiece con https://")

    is_yt, vid, lid = parse_youtube(url)
    if is_yt and lid and playlist:
        target = url if lid.startswith("RD") else f"https://www.youtube.com/playlist?list={lid}"
        return _playlist_payload(_flat_extract(target))
    if is_yt and vid:
        try:
            entry = _oembed(vid)  # ~200 ms frente a ~3 s de una extracción completa
        except Exception:
            info = _flat_extract(watch_url(vid))
            entry = _entry(info | {"ie_key": "Youtube", "id": vid}) or {}
            if not entry:
                raise ApiError("No se pudo leer ese video.")
        result: dict[str, Any] = {"kind": "video", "entries": [entry]}
        if lid and not lid.startswith(("LL", "WL")):
            playlist_url = url if lid.startswith("RD") else f"https://www.youtube.com/playlist?list={lid}"
            result["playlist"] = {"url": playlist_url, "mix": lid.startswith("RD")}
        return result

    if is_yt and lid:
        return _playlist_payload(_flat_extract(f"https://www.youtube.com/playlist?list={lid}"))

    info = _flat_extract(url)
    if info.get("_type") == "playlist" or info.get("entries"):
        return _playlist_payload(info)
    entry = _entry(info)
    if not entry:
        raise ApiError("No encontré nada descargable en ese enlace.")
    return {"kind": "video", "entries": [entry]}


# ── Búsqueda ────────────────────────────────────────────────────────────────────

_search_cache: OrderedDict[tuple[str, int], tuple[float, list[dict[str, Any]]]] = OrderedDict()
_search_lock = threading.Lock()
_SEARCH_TTL = 600


def search(query: str, limit: int = 18) -> list[dict[str, Any]]:
    query = " ".join((query or "").split())[:120]
    if not query:
        raise ApiError("Escribe algo para buscar.")
    limit = max(1, min(int(limit or 18), 40))
    key = (query.lower(), limit)

    with _search_lock:
        hit = _search_cache.get(key)
        if hit and time.monotonic() - hit[0] < _SEARCH_TTL:
            _search_cache.move_to_end(key)
            return hit[1]

    info = _flat_extract(f"ytsearch{limit + 4}:{query}", limit=limit + 4)
    raws = [
        raw for raw in info.get("entries") or []
        # Los directos 24/7 y estrenos no se pueden descargar: fuera de los resultados.
        if raw.get("live_status") not in ("is_live", "is_upcoming", "post_live")
    ]
    results = [e for e in (_entry(raw) for raw in raws) if e][:limit]

    with _search_lock:
        _search_cache[key] = (time.monotonic(), results)
        while len(_search_cache) > 60:
            _search_cache.popitem(last=False)
    return results


# ── Errores comprensibles ───────────────────────────────────────────────────────

_ERRORS = (
    (("private video", "video privado"), "Este video es privado."),
    (("confirm your age", "age-restricted", "inappropriate for some users"), "Tiene restricción de edad y YouTube pide iniciar sesión."),
    (("not a bot",), "YouTube pidió verificación anti-bot. Espera unos minutos y reintenta."),
    (("members-only", "join this channel"), "Es contenido exclusivo para miembros del canal."),
    (("not available in your country", "geo restrict", "geo-restrict"), "No está disponible en tu país."),
    (("live event will begin", "premieres in", "is offline", "this live event"), "Es un directo o estreno que aún no se puede descargar."),
    (("ffmpeg", "ffprobe"), "Falta ffmpeg para convertir el archivo. Reinstala las dependencias."),
    (("no space left", "errno 28", "disk full"), "No queda espacio en el destino."),
    (("device is not ready", "winerror 21", "winerror 1167", "dispositivo no está listo", "no such device"), "Se desconectó la USB durante la copia. Conéctala y pulsa reintentar."),
    (("permission denied", "errno 13", "access is denied", "read-only file system"), "No hay permiso para escribir en el destino (¿USB protegida?)."),
    (("requested format is not available", "no video formats"), "No hay un formato compatible para este video."),
    (("unsupported url",), "Ese enlace no es compatible."),
    (("http error 403", "403: forbidden"), "YouTube rechazó la descarga (403). Actualiza el motor y reintenta."),
    (("http error 429", "too many requests"), "Demasiadas solicitudes: YouTube pidió una pausa. Reintenta en unos minutos."),
    (("video unavailable", "video no disponible", "is not available", "has been removed", "no longer available", "account associated with this video has been terminated", "copyright claim"), "El video ya no está disponible en YouTube."),
    (("file too large", "errno 27", "efbig"), "El archivo pesa más de 4 GB y la USB está en FAT32: formatéala en exFAT."),
    (("getaddrinfo", "timed out", "connection", "network is unreachable", "temporary failure", "incompleteread", "remote end closed"), "Problema de conexión a internet."),
)

# Qué hacer ante cada fallo: buscar otra versión, reintentar solo, o rendirse y avisar.
_UNAVAILABLE = (
    "private video", "video privado", "video unavailable", "video no disponible", "is not available",
    "has been removed", "no longer available", "not available in your country", "geo restrict",
    "geo-restrict", "members-only", "join this channel", "confirm your age", "age-restricted",
    "inappropriate for some users", "account associated with this video has been terminated",
    "copyright claim",
)
_TRANSIENT = (
    "getaddrinfo", "timed out", "timeout", "connection", "network is unreachable", "temporary failure",
    "incompleteread", "remote end closed", "http error 500", "http error 502", "http error 503",
    "http error 504", "ssl", "errno 10054", "errno 10060",
)


def classify(exc: BaseException | str) -> str:
    """'unavailable' (buscar otra versión), 'transient' (reintentar) o 'fatal'."""
    low = _ANSI.sub("", str(exc)).lower()
    if "requested format" in low or "no space left" in low or "errno 28" in low:
        return "fatal"
    if any(n in low for n in _UNAVAILABLE):
        return "unavailable"
    if any(n in low for n in _TRANSIENT):
        return "transient"
    return "fatal"


# ── Otra versión de una canción que ya no existe ────────────────────────────────

_FILLER = {"feat", "ft", "featuring", "con", "with", "x", "y", "and", "the", "el", "la", "los", "las", "de", "del"}
_UNWANTED = (
    "live", "en vivo", "cover", "karaoke", "instrumental", "8d", "slowed", "reverb", "sped up", "nightcore",
    "remix", "acoustic", "acustico", "acústico", "reaccion", "reacción", "reaction", "tutorial", "bass boosted",
    "1 hour", "1 hora", "mix",
)


def _tokens(text: str | None) -> set[str]:
    import unicodedata

    folded = unicodedata.normalize("NFKD", (text or "").lower())
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    words = re.sub(r"[^a-z0-9]+", " ", folded).split()
    return {w for w in words if w not in _FILLER}


def _coverage(target: set[str], text: str | None) -> float:
    if not target:
        return 0.0
    return len(target & _tokens(text)) / len(target)


def _unwanted(original: str, candidate: str) -> bool:
    """Evita cambiar la canción original por un en vivo, un cover, un remix..."""
    original, candidate = original.lower(), candidate.lower()
    return any(re.search(rf"\b{re.escape(w)}\b", candidate) and w not in original for w in _UNWANTED)


def find_alternatives(title: str, channel: str, exclude: str | None = None, limit: int = 4) -> list[dict[str, Any]]:
    """Busca la misma canción subida en otro video (YouTube Music primero, luego YouTube)."""
    from . import naming

    meta = naming.describe(title or "", channel or "", clean=True)
    track = meta.track or naming.clean_title(title or "")
    artist = meta.artist or ""
    want_track, want_artist = _tokens(track), _tokens(artist)
    if not want_track:
        return []
    query = " ".join(part for part in (artist, track) if part)[:120]
    scored: dict[str, tuple[float, dict[str, Any]]] = {}

    def consider(raw: dict[str, Any], score: float) -> None:
        entry = _entry(raw)
        vid = raw.get("id")
        if not entry or not vid or vid == exclude or _unwanted(title or "", entry["title"]):
            return
        if vid not in scored or scored[vid][0] < score:
            scored[vid] = (score, entry)

    # 1) YouTube Music: canciones oficiales. Solo trae el título, la búsqueda ya filtra el artista.
    try:
        info = _flat_extract(f"https://music.youtube.com/search?q={urllib.parse.quote_plus(query)}#songs", limit=6)
        for rank, raw in enumerate(info.get("entries") or []):
            cover = _coverage(want_track, raw.get("title"))
            if cover >= 0.8:
                consider(raw | {"ie_key": "Youtube"}, 1.2 + cover - rank * 0.05)
    except ApiError:
        pass

    # 2) YouTube normal: comprueba también que el artista aparezca en el título o el canal.
    if len(scored) < limit:
        try:
            info = _flat_extract(f"ytsearch8:{query}", limit=8)
            for rank, raw in enumerate(info.get("entries") or []):
                if raw.get("live_status") in ("is_live", "is_upcoming", "post_live"):
                    continue
                text = f"{raw.get('title') or ''} {raw.get('channel') or raw.get('uploader') or ''}"
                cover = _coverage(want_track, raw.get("title"))
                by = _coverage(want_artist, text) if want_artist else 1.0
                if cover >= 0.8 and by >= 0.5:
                    consider(raw, 0.7 * cover + 0.3 * by - rank * 0.03)
        except ApiError:
            pass

    ranked = sorted(scored.values(), key=lambda item: item[0], reverse=True)
    return [entry for _, entry in ranked[:limit]]


def friendly_error(exc: BaseException | str) -> str:
    message = _ANSI.sub("", str(exc)).strip()
    low = message.lower()
    for needles, text in _ERRORS:
        if any(n in low for n in needles):
            return text
    message = re.sub(r"^(ERROR:\s*)?(\[[^\]]+\]\s*)?([\w-]{6,}:\s*)?", "", message)
    message = message.split("\n")[0].strip()
    return (message[:160] + "…") if len(message) > 160 else (message or "Error desconocido.")
