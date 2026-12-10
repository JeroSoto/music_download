"""Cola de descargas: trabajos, concurrencia regulable y bus de eventos (SSE)."""

from __future__ import annotations

import itertools
import logging
import queue
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import engine, naming
from .engine import ApiError

log = logging.getLogger("crimson")

ACTIVE = {"queued", "fetching", "downloading", "processing"}
FINISHED = {"done", "error", "cancelled"}
MP3_QUALITIES = {"128", "192", "256", "320"}
MP4_QUALITIES = {"360", "480", "720", "1080"}


class EventBus:
    """Difunde eventos a cada cliente SSE conectado (una cola por cliente)."""

    def __init__(self) -> None:
        self._subs: set[queue.SimpleQueue] = set()
        self._lock = threading.Lock()
        self.ever_connected = False

    def subscribe(self) -> queue.SimpleQueue:
        q: queue.SimpleQueue = queue.SimpleQueue()
        with self._lock:
            self._subs.add(q)
            self.ever_connected = True
        return q

    def unsubscribe(self, q: queue.SimpleQueue) -> None:
        with self._lock:
            self._subs.discard(q)

    @property
    def count(self) -> int:
        return len(self._subs)

    def publish(self, event: str, data: Any) -> None:
        with self._lock:
            subs = tuple(self._subs)
        for q in subs:
            q.put((event, data))


_PUBLIC = (
    "id", "key", "url", "title", "channel", "thumb", "duration", "fmt", "quality", "status",
    "stage", "progress", "speed", "eta", "size", "filepath", "error", "existed", "dest",
)


@dataclass(eq=False)
class Job:
    id: str
    key: str
    url: str
    title: str
    channel: str
    thumb: str | None
    duration: float | None
    fmt: str
    quality: str
    dest_dir: str
    opts: dict[str, Any]
    playlist: str | None = None
    index: int | None = None
    status: str = "queued"
    stage: str = "En espera"
    progress: float = 0.0
    speed: float | None = None
    eta: int | None = None
    size: int | None = None
    filepath: str | None = None
    error: str | None = None
    existed: bool = False
    parts: int = 1
    cancel_event: threading.Event = field(default_factory=threading.Event)
    _emit: Callable[[dict[str, Any]], None] | None = None
    _last_emit: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def dest(self) -> str:
        return self.dest_dir

    def public(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in _PUBLIC}

    def update(self, force: bool = False, **changes: Any) -> None:
        with self._lock:
            changed_state = False
            dirty = False
            for key, value in changes.items():
                if getattr(self, key) != value:
                    setattr(self, key, value)
                    dirty = True
                    if key in ("status", "stage", "title", "error"):
                        changed_state = True
            if not dirty and not force:
                return
            now = time.monotonic()
            # El progreso se limita a ~6 eventos/s por pista; los cambios de estado salen al instante.
            if not (force or changed_state) and now - self._last_emit < 0.16:
                return
            self._last_emit = now
            payload = self.public()
        if self._emit:
            self._emit(payload)

    def reset(self) -> None:
        self.cancel_event = threading.Event()
        self.update(
            force=True, status="queued", stage="En espera", progress=0.0, speed=None, eta=None,
            size=None, error=None, existed=False, parts=1,
        )


class JobManager:
    def __init__(self, bus: EventBus, on_finished: Callable[[Job], None] | None = None) -> None:
        self.bus = bus
        self.jobs: dict[str, Job] = {}
        self._pending: deque[Job] = deque()
        self._running = 0
        self.limit = 3
        self._lock = threading.RLock()
        self._on_finished = on_finished

    # ── Consultas ──
    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return [j.public() for j in self.jobs.values()]

    def active_count(self) -> int:
        with self._lock:
            return sum(1 for j in self.jobs.values() if j.status in ACTIVE)

    def active_on(self, root: str) -> bool:
        root = root.rstrip("\\/").lower()
        with self._lock:
            return any(j.status in ACTIVE and j.dest_dir.lower().startswith(root) for j in self.jobs.values())

    # ── Altas ──
    def submit(self, items: list[dict[str, Any]], settings: dict[str, Any]) -> list[dict[str, Any]]:
        if not items:
            raise ApiError("No hay canciones para descargar.")
        if len(items) > 1000:
            raise ApiError("Demasiadas canciones de una vez (máximo 1000).")

        dest = str(settings.get("dest") or "").strip()
        if not dest:
            raise ApiError("Elige un destino (tu USB o una carpeta) antes de descargar.")
        base = Path(dest).expanduser()
        if not base.exists():
            raise ApiError("El destino ya no está disponible. ¿Desconectaste la USB?")

        ascii_only = bool(settings.get("ascii"))
        folder = naming.safe_folder(settings.get("folder"), ascii_only)
        root = base / folder if folder else base
        try:
            root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ApiError(engine.friendly_error(exc)) from exc

        mp3_q = str(settings.get("mp3Quality") or "192")
        mp4_q = str(settings.get("mp4Quality") or "720")
        mp3_q = mp3_q if mp3_q in MP3_QUALITIES else "192"
        mp4_q = mp4_q if mp4_q in MP4_QUALITIES else "720"
        opts = {
            "cover": bool(settings.get("cover", True)),
            "clean": bool(settings.get("clean", True)),
            "ascii": ascii_only,
            "folder": folder,
        }
        numbering = bool(settings.get("numbering"))
        per_playlist = bool(settings.get("playlistFolders", True))
        counters: dict[Path, itertools.count] = {}

        created: list[Job] = []
        for item in items:
            url = str(item.get("url") or "").strip()
            if not url.lower().startswith(("http://", "https://")):
                continue
            fmt = "mp4" if item.get("fmt") == "mp4" else "mp3"
            playlist = (item.get("playlist") or None) if per_playlist else None
            sub = naming.safe_folder(playlist, ascii_only) if playlist else ""
            target = root / sub if sub else root
            index = None
            if numbering:
                if target not in counters:
                    counters[target] = itertools.count(naming.next_index(target))
                index = next(counters[target])
            job = Job(
                id=uuid.uuid4().hex[:12],
                key=str(item.get("key") or url),
                url=url,
                title=str(item.get("title") or url)[:300],
                channel=str(item.get("channel") or "")[:120],
                thumb=item.get("thumb"),
                duration=item.get("duration"),
                fmt=fmt,
                quality=mp3_q if fmt == "mp3" else mp4_q,
                dest_dir=str(target),
                opts=opts | {"folder": folder},
                playlist=playlist,
                index=index,
            )
            job._emit = self._publish
            created.append(job)

        if not created:
            raise ApiError("Ningún enlace válido para descargar.")

        self.set_limit(settings.get("parallel", self.limit))
        with self._lock:
            for job in created:
                self.jobs[job.id] = job
                self._pending.append(job)
        for job in created:
            self._publish(job.public())
        self._pump()
        return [j.public() for j in created]

    def set_limit(self, value: Any) -> None:
        try:
            self.limit = max(1, min(int(value), 6))
        except (TypeError, ValueError):
            pass
        self._pump()

    # ── Acciones ──
    def cancel(self, ids: list[str]) -> None:
        with self._lock:
            for job_id in ids:
                job = self.jobs.get(job_id)
                if not job or job.status in FINISHED:
                    continue
                job.cancel_event.set()
                if job in self._pending:
                    self._pending.remove(job)
                    job.update(force=True, status="cancelled", stage="Cancelado", speed=None, eta=None)

    def retry(self, ids: list[str]) -> None:
        with self._lock:
            for job_id in ids:
                job = self.jobs.get(job_id)
                if job and job.status in ("error", "cancelled"):
                    job.reset()
                    self._pending.append(job)
        self._pump()

    def clear(self, ids: list[str] | None = None) -> None:
        with self._lock:
            targets = ids if ids is not None else list(self.jobs)
            for job_id in targets:
                job = self.jobs.get(job_id)
                if job and job.status not in ACTIVE:
                    del self.jobs[job_id]

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    # ── Motor ──
    def _publish(self, payload: dict[str, Any]) -> None:
        self.bus.publish("job", payload)

    def _pump(self) -> None:
        with self._lock:
            while self._running < self.limit and self._pending:
                job = self._pending.popleft()
                if job.cancel_event.is_set():
                    continue
                self._running += 1
                threading.Thread(target=self._work, args=(job,), name=f"job-{job.id}", daemon=True).start()

    def _work(self, job: Job) -> None:
        try:
            job.update(force=True, status="fetching", stage="Analizando enlace", progress=0.0)
            engine.ytdlp()
            from . import downloader

            try:
                downloader.run(job)
            except downloader.AlreadyThere:
                job.update(force=True, status="done", stage="Ya estaba en el destino", progress=1.0,
                           existed=True, speed=None, eta=None)
            except downloader.Cancelled:
                job.update(force=True, status="cancelled", stage="Cancelado", speed=None, eta=None)
        except Exception as exc:  # noqa: BLE001 - cualquier fallo se muestra en la tarjeta
            if job.cancel_event.is_set():
                job.update(force=True, status="cancelled", stage="Cancelado", speed=None, eta=None)
            else:
                log.info("Fallo en %s: %s", job.url, exc)
                job.update(force=True, status="error", stage="Error", error=engine.friendly_error(exc),
                           speed=None, eta=None)
        finally:
            with self._lock:
                self._running -= 1
            if self._on_finished:
                try:
                    self._on_finished(job)
                except Exception:  # pragma: no cover
                    log.exception("on_finished falló")
            self._pump()
