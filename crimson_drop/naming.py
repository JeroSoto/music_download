"""Limpieza de títulos y nombres de archivo seguros para memorias USB y autoestéreos.

Funciones puras (sin red ni yt-dlp) para que sean fáciles de probar.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

# Palabras que delatan "ruido" entre paréntesis: (Official Video), [Letra], (Audio Oficial)...
_NOISE = (
    r"(?:official|oficial|video|vídeo|videoclip|clip|audio|lyrics?|letra|"
    r"visuali[sz]er|hd|hq|4k|8k|mv|m/v|remaster(?:ed)?|explicit|explícito|color\s*coded)"
)
_BRACKETED = re.compile(
    r"\s*[\(\[【「](?=[^\)\]】」]*\b" + _NOISE + r"\b)[^\)\]】」]*[\)\]】」]", re.IGNORECASE
)
_NOISE_ANY = re.compile(r"\b" + _NOISE + r"\b", re.IGNORECASE)
_PIPE = re.compile(r"\s*[|｜]\s*")
_HASHTAG = re.compile(r"(?<!\w)#[\w-]+")
_SPACES = re.compile(r"\s+")
_SPLIT = re.compile(r"\s+[-–—~]\s+")
_EDGE_JUNK = " -–—|·,.:;_~"

_INVALID_CHARS = re.compile(r'[<>"/\\|?*\x00-\x1f]')
_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
_INDEX_PREFIX = re.compile(r"^(\d{1,3})\s*[-._ ]")


@dataclass(frozen=True)
class TrackMeta:
    artist: str
    track: str
    named: bool  # True si artista/canción salen del título o de YouTube Music


def _strip_symbols(text: str) -> str:
    """Quita emojis y símbolos decorativos (♪ ★ 🔥) que muchos autos muestran como '?'."""
    out = []
    for ch in text:
        if ch in "‍️":
            continue
        if unicodedata.category(ch) in ("So", "Sk", "Cs", "Co", "Cn"):
            out.append(" ")
            continue
        out.append(ch)
    return "".join(out)


def tidy(text: str | None) -> str:
    text = unicodedata.normalize("NFC", text or "")
    return _SPACES.sub(" ", text).strip(_EDGE_JUNK + " ")


def clean_title(title: str | None) -> str:
    """'Artista - Canción (Official Video) [HD] 🔥 #music' → 'Artista - Canción'."""
    text = _strip_symbols(unicodedata.normalize("NFC", title or ""))
    text = _HASHTAG.sub(" ", text)
    previous = None
    while previous != text:  # puede haber varios bloques seguidos
        previous = text
        text = _BRACKETED.sub("", text)
    parts = _PIPE.split(text)
    if len(parts) > 1:
        text = " | ".join([parts[0], *(p for p in parts[1:] if not _NOISE_ANY.search(p))])
    cleaned = tidy(text)
    return cleaned or tidy(title)


def clean_channel(channel: str | None) -> str:
    text = tidy(channel)
    text = re.sub(r"\s*-\s*topic$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"(?<=\w)vevo$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+(official|oficial)$", "", text, flags=re.IGNORECASE)
    return tidy(text)


def _unquote(text: str) -> str:
    if len(text) > 2 and text[0] in "\"'“‘«" and text[-1] in "\"'”’»":
        return text[1:-1].strip()
    return text


def describe(
    title: str | None,
    channel: str | None = "",
    artist: str | None = None,
    track: str | None = None,
    clean: bool = True,
) -> TrackMeta:
    """Deduce artista y canción. Prioridad: metadatos de YouTube Music → 'A - B' → canal."""
    if artist and track:
        return TrackMeta(tidy(artist), clean_title(track) if clean else tidy(track), True)

    text = clean_title(title) if clean else tidy(title)
    pieces = _SPLIT.split(text, maxsplit=1)
    if len(pieces) == 2:
        left, right = tidy(pieces[0]), _unquote(tidy(pieces[1]))
        if left and right and len(left) <= 60:
            return TrackMeta(left, right, True)
    return TrackMeta(clean_channel(channel), text or "Sin título", False)


def to_ascii(text: str) -> str:
    """'Canción Ñandú' → 'Cancion Nandu' (para autoestéreos antiguos)."""
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def safe_filename(name: str, ascii_only: bool = False, max_len: int = 120) -> str:
    text = unicodedata.normalize("NFC", name or "")
    if ascii_only:
        text = to_ascii(text)
    text = text.replace(":", " -")
    text = _INVALID_CHARS.sub(" ", text)
    text = _SPACES.sub(" ", text).strip(" .")
    if len(text) > max_len:
        text = text[:max_len].rstrip(" .-")
    if text.split(".")[0].upper() in _RESERVED:
        text = f"{text}_"
    return text or "pista"


def safe_folder(name: str | None, ascii_only: bool = False) -> str:
    """Nombre de carpeta seguro, o '' si el usuario la dejó vacía (= raíz del destino)."""
    if not name or not name.strip():
        return ""
    return safe_filename(name, ascii_only=ascii_only, max_len=80)


def build_stem(meta: TrackMeta, index: int | None = None, ascii_only: bool = False) -> str:
    base = f"{meta.artist} - {meta.track}" if meta.named and meta.artist else meta.track
    if index:
        base = f"{index:02d} - {base}"
    return safe_filename(base, ascii_only=ascii_only)


def next_index(folder: Path) -> int:
    """Siguiente número de pista según los archivos 'NN - ...' que ya hay en la carpeta."""
    highest = 0
    try:
        for entry in folder.iterdir():
            match = _INDEX_PREFIX.match(entry.name)
            if match:
                highest = max(highest, int(match.group(1)))
    except OSError:
        pass
    return highest + 1
