"""Cola de descargas: trabajos, procesos trabajadores, vigilante anti-cuelgues y eventos (SSE).

Cada pista se descarga en su propio proceso (ver worker.py). Así:
- Cancelar es inmediato: se termina el proceso con ffmpeg/node incluidos.
- Si una descarga deja de avanzar, el vigilante la reinicia sola (hasta 3 intentos).
- Un fallo de red se reintenta solo; la app nunca queda esperando para siempre.
- La interfaz sigue fluida aunque haya varias conversiones pesadas a la vez.
"""

from __future__ import annotations

import itertools
import json
import logging
import queue
import shutil
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import config, engine, naming, procs
from .engine import ApiError

log = logging.getLogger("crimson")

ACTIVE = {"queued", "fetching", "downloading", "processing", "saving"}
FINISHED = {"done", "error", "cancelled"}
MP3_QUALITIES = {"128", "192", "256", "320"}
MP4_QUALITIES = {"360", "480", "720", "1080"}
MAX_ATTEMPTS = 3

# Segundos sin avance tras los que el vigilante da por colgada una fase.
_STALL = {"queued": 60, "fetching": 150, "downloading": 90, "saving": 120}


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
    "stage", "progress", "speed", "eta", "size", "filepath", "error", "existed", "note", "dest",
)
# Campos que un proceso trabajador puede cambiar.
_FROM_WORKER = frozenset({
    "status", "stage", "progress", "speed", "eta", "title", "channel", "duration", "filepath", "size",
})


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
    note: str | None = None
    attempt: int = 0
    cancel_event: threading.Event = field(default_factory=threading.Event)
    worker: procs.Worker | None = None
    stalled: bool = False
    last_activity: float = field(default_factory=time.monotonic)
    _bytes: int = -1
    _emit: Callable[[dict[str, Any]], None] | None = None
    _last_emit: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def dest(self) -> str:
        return self.dest_dir

    def public(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in _PUBLIC}

    def touch(self) -> None:
        self.last_activity = time.monotonic()

    def update(self, force: bool = False, **changes: Any) -> bool:
        with self._lock:
            changed_state = False
            dirty = False
            for key, value in changes.items():
                if getattr(self, key) != value:
                    setattr(self, key, value)
                    dirty = True
                    if key in ("status", "stage", "title", "error", "note"):
                        changed_state = True
            if not dirty and not force:
                return False
            now = time.monotonic()
            # El progreso se limita a ~6 eventos/s por pista; los cambios de estado salen al instante.
            if not (force or changed_state) and now - self._last_emit < 0.16:
                return dirty
            self._last_emit = now
            payload = self.public()
        if self._emit:
            self._emit(payload)
        return dirty

    def reset(self) -> None:
        self.cancel_event = threading.Event()
        self.attempt = 0
        self.stalled = False
        self.touch()
        self.update(
            force=True, status="queued", stage="En espera", progress=0.0, speed=None, eta=None,
            size=None, error=None, existed=False, note=None,
        )


class JobManager:
    def __init__(
        self,
        bus: EventBus,
        on_finished: Callable[[Job], None] | None = None,
        is_usb: Callable[[str], bool] | None = None,
    ) -> None:
        self.bus = bus
        self.jobs: dict[str, Job] = {}
        self._pending: deque[Job] = deque()
        self._running = 0
        self.limit = 3
        self._lock = threading.RLock()
        self._on_finished = on_finished
        self._is_usb = is_usb or (lambda _path: False)
        self._spare: procs.Worker | None = None
        self._spare_lock = threading.Lock()
        self._closing = threading.Event()
        self._watchdog = threading.Thread(target=self._watch, name="watchdog", daemon=True)
        self._watchdog.start()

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
            "substitute": bool(settings.get("substitute", True)),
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
            duration = item.get("duration")
            job = Job(
                id=uuid.uuid4().hex[:12],
                key=str(item.get("key") or url),
                url=url,
                title=str(item.get("title") or url)[:300],
                channel=str(item.get("channel") or "")[:120],
                thumb=item.get("thumb"),
                duration=duration if isinstance(duration, (int, float)) else None,
                fmt=fmt,
                quality=mp3_q if fmt == "mp3" else mp4_q,
                dest_dir=str(target),
                opts=dict(opts),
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
        to_kill: list[procs.Worker] = []
        with self._lock:
            for job_id in ids:
                job = self.jobs.get(job_id)
                if not job or job.status in FINISHED:
                    continue
                job.cancel_event.set()
                if job in self._pending:
                    self._pending.remove(job)
                    job.update(force=True, status="cancelled", stage="Cancelado", speed=None, eta=None)
                elif job.worker:
                    to_kill.append(job.worker)
                else:
                    # Entre dos intentos: se marca ya y el hilo del trabajo lo verá al instante.
                    job.update(force=True, status="cancelled", stage="Cancelado", speed=None, eta=None)
        for worker in to_kill:
            worker.kill()

    def retry(self, ids: list[str]) -> None:
        with self._lock:
            for job_id in ids:
                job = self.jobs.get(job_id)
                if job and job.status in ("error", "cancelled") and not job.worker:
                    job.reset()
                    self._pending.append(job)
        self._pump()

    def clear(self, ids: list[str] | None = None) -> None:
        with self._lock:
            targets = ids if ids is not None else list(self.jobs)
            for job_id in targets:
                job = self.jobs.get(job_id)
                if job and job.status not in ACTIVE and not job.worker:
                    del self.jobs[job_id]

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def close(self) -> None:
        """Al salir: termina todas las descargas y el proceso de reserva."""
        self._closing.set()
        with self._lock:
            self._pending.clear()
            workers = [j.worker for j in self.jobs.values() if j.worker]
            for job in self.jobs.values():
                if job.status in ACTIVE:
                    job.cancel_event.set()
        with self._spare_lock:
            spare, self._spare = self._spare, None
        for worker in workers:
            worker.kill()
        if spare:
            spare.close()

    # ── Procesos trabajadores ──
    @staticmethod
    def _spawn() -> procs.Worker:
        return procs.Worker([procs.python_exe(), "-m", "crimson_drop.worker"], cwd=config.ROOT_DIR)

    def prewarm(self) -> None:
        """Deja un trabajador de reserva con yt-dlp ya cargado: la próxima descarga arranca al instante."""
        if self._closing.is_set():
            return
        with self._spare_lock:
            if self._spare and self._spare.alive:
                return
            try:
                self._spare = self._spawn()
            except OSError:
                log.exception("No se pudo preparar un trabajador de reserva")
                self._spare = None

    def _take_worker(self) -> procs.Worker:
        with self._spare_lock:
            worker, self._spare = self._spare, None
        if worker is None or not worker.alive:
            if worker:
                worker.close()
            worker = self._spawn()
        threading.Thread(target=self.prewarm, name="prewarm", daemon=True).start()
        return worker

    # ── Motor ──
    def _publish(self, payload: dict[str, Any]) -> None:
        self.bus.publish("job", payload)

    def _pump(self) -> None:
        with self._lock:
            while self._running < self.limit and self._pending and not self._closing.is_set():
                job = self._pending.popleft()
                if job.cancel_event.is_set():
                    continue
                self._running += 1
                job.touch()
                threading.Thread(target=self._work, args=(job,), name=f"job-{job.id}", daemon=True).start()

    def _work(self, job: Job) -> None:
        try:
            for attempt in range(1, MAX_ATTEMPTS + 1):
                job.attempt = attempt
                outcome, message = self._run_once(job)
                if outcome in ("done", "error", "cancelled"):
                    return
                # Se colgó, se cayó la red o el proceso murió: reintento automático.
                if job.cancel_event.is_set():
                    self._mark_cancelled(job)
                    return
                if attempt == MAX_ATTEMPTS:
                    job.update(force=True, status="error", stage="Error", error=message, speed=None, eta=None)
                    return
                log.info("Reintentando %s (%s): %s", job.url, attempt + 1, message)
                job.touch()
                job.update(force=True, status="fetching", stage=f"Reintentando ({attempt + 1}/{MAX_ATTEMPTS})",
                           progress=0.0, speed=None, eta=None)
                if job.cancel_event.wait(2 * attempt):
                    self._mark_cancelled(job)
                    return
        except Exception as exc:  # noqa: BLE001 - nunca dejar una pista "colgada" en la interfaz
            log.exception("Fallo inesperado en %s", job.url)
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

    @staticmethod
    def _mark_cancelled(job: Job) -> None:
        job.update(force=True, status="cancelled", stage="Cancelado", speed=None, eta=None)

    def _run_once(self, job: Job) -> tuple[str, str]:
        """Un intento en un proceso propio. Devuelve (resultado, mensaje)."""
        if job.cancel_event.is_set():
            self._mark_cancelled(job)
            return "cancelled", ""
        try:
            worker = self._take_worker()
        except OSError as exc:
            log.exception("No se pudo lanzar el proceso de descarga")
            return "retry", f"No se pudo iniciar la descarga: {exc}"
        worker.tag = job.id
        tmp = config.TMP_DIR / job.id
        job.stalled = False
        job._bytes = -1
        job.touch()
        with self._lock:
            job.worker = worker
        if job.attempt == 1:
            job.update(force=True, status="fetching", stage="Analizando enlace", progress=0.0)
        if job.cancel_event.is_set():  # cancelado justo mientras arrancaba
            worker.kill()

        spec = {
            "id": job.id, "url": job.url, "title": job.title, "channel": job.channel,
            "duration": job.duration, "fmt": job.fmt, "quality": job.quality, "dest_dir": job.dest_dir,
            "opts": job.opts, "playlist": job.playlist, "index": job.index, "tmp": str(tmp),
            "usb": self._safe_is_usb(job.dest_dir),
        }
        result: tuple[str, dict[str, Any]] | None = None
        try:
            assert worker.proc.stdin and worker.proc.stdout
            worker.proc.stdin.write((json.dumps(spec, ensure_ascii=False) + "\n").encode("utf-8"))
            worker.proc.stdin.close()
            for raw in worker.proc.stdout:
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                ev = msg.pop("ev", "")
                if ev == "update":
                    self._apply(job, msg)
                elif ev in ("done", "error"):
                    result = (ev, msg)
        except OSError:
            pass  # el proceso murió (cancelado o colgado): se resuelve abajo
        finally:
            tail = list(worker.stderr_tail)
            worker.close()
            with self._lock:
                job.worker = None
            shutil.rmtree(tmp, ignore_errors=True)

        if job.cancel_event.is_set() and not (result and result[0] == "done"):
            self._cleanup_partial(job)
            self._mark_cancelled(job)
            return "cancelled", ""
        if result is None:
            self._cleanup_partial(job)
            if job.stalled:
                return "retry", "La descarga se quedó sin avanzar varias veces. Revisa tu conexión y reintenta."
            log.warning("El proceso de %s terminó sin respuesta: %s", job.url, " | ".join(tail[-5:]))
            return "retry", "El proceso de descarga se cerró inesperadamente."

        ev, msg = result
        if ev == "done":
            existed = bool(msg.get("existed"))
            job.update(
                force=True, status="done", stage="Ya estaba en el destino" if existed else "Listo",
                progress=1.0, filepath=msg.get("filepath") or job.filepath, size=msg.get("size"),
                existed=existed, note=msg.get("note"), speed=None, eta=None, error=None,
            )
            return "done", ""
        message = str(msg.get("message") or "Error desconocido.")
        if msg.get("kind") == "transient":
            return "retry", message
        job.update(force=True, status="error", stage="Error", error=message, speed=None, eta=None)
        return "error", message

    def _apply(self, job: Job, msg: dict[str, Any]) -> None:
        advanced = msg.pop("bytes", None)
        changes = {k: v for k, v in msg.items() if k in _FROM_WORKER}
        if job.cancel_event.is_set():
            return
        if job.update(**changes) and ("status" in changes or "stage" in changes):
            job.touch()
        if advanced is not None and advanced != job._bytes:
            job._bytes = advanced
            job.touch()

    def _safe_is_usb(self, path: str) -> bool:
        try:
            return bool(self._is_usb(path))
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    def _cleanup_partial(job: Job) -> None:
        if job.filepath:
            Path(job.filepath + ".part").unlink(missing_ok=True)

    # ── Vigilante ──
    @staticmethod
    def _stall_limit(job: Job) -> float:
        if job.status == "processing":
            # ffmpeg no informa avance: margen proporcional a la duración (1 h de audio ≈ 1 min).
            return 180 + (job.duration or 900) * 0.25
        if job.status == "saving" and job.stage.startswith("Terminando"):
            return 900  # vaciar la caché de escritura de una USB lenta puede tardar
        return _STALL.get(job.status, 150)

    def _watch(self) -> None:
        while not self._closing.wait(2):
            now = time.monotonic()
            with self._lock:
                running = [j for j in self.jobs.values() if j.worker and j.status in ACTIVE]
            for job in running:
                idle = now - job.last_activity
                if idle > self._stall_limit(job) and not job.stalled:
                    log.warning("Sin avance en %s (%s, %.0fs): reiniciando el intento", job.url, job.stage, idle)
                    job.stalled = True
                    worker = job.worker
                    if worker:
                        worker.kill()
