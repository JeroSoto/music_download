"""Servidor HTTP local (solo librería estándar): API JSON, eventos en vivo (SSE) y archivos estáticos.

Escucha únicamente en 127.0.0.1 y exige la cabecera X-Crimson en cada POST, así ninguna
página web externa puede disparar acciones en tu equipo.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from . import __app_name__, __version__, config, drives, engine, procs
from .engine import ApiError
from .jobs import EventBus, JobManager

log = logging.getLogger("crimson")

_MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".json": "application/json",
    ".webmanifest": "application/manifest+json",
    ".woff2": "font/woff2",
}
_MAX_BODY = 4 * 1024 * 1024
_NO_WINDOW = procs.NO_WINDOW
_PING_EVERY = 5  # s entre latidos del canal de eventos (la interfaz reconecta si faltan 3)

# Las consultas a YouTube corren aparte con tiempo límite: la interfaz siempre recibe respuesta.
_LOOKUPS = ThreadPoolExecutor(max_workers=8, thread_name_prefix="lookup")


def bounded(fn: Callable[..., Any], *args: Any, timeout: float, **kwargs: Any) -> Any:
    future = _LOOKUPS.submit(fn, *args, **kwargs)
    try:
        return future.result(timeout=timeout)
    except FutureTimeout as exc:
        raise ApiError("YouTube está tardando demasiado en responder. Intenta de nuevo en un momento.", 504) from exc


class App:
    """Estado compartido del proceso: trabajos, unidades, eventos y ciclo de vida."""

    def __init__(self, port: int, auto_exit: bool = False) -> None:
        self.port = port
        self.auto_exit = auto_exit
        self.bus = EventBus()
        self.watcher = drives.DriveWatcher(self._drives_changed)
        self.jobs = JobManager(self.bus, on_finished=self._job_finished, is_usb=self._is_usb)
        self.httpd: ThreadingHTTPServer | None = None
        self.stopping = threading.Event()
        self.hold_until = 0.0
        self._zips: dict[str, tuple[Path, str, float]] = {}
        self._dialog_lock = threading.Lock()
        self._update_lock = threading.Lock()

    # ── Ciclo de vida ──
    def start(self) -> None:
        config.ensure_dirs()
        self._clean_cache()
        threading.Thread(target=self._warmup, name="warmup", daemon=True).start()
        self.watcher.start()
        if self.auto_exit:
            threading.Thread(target=self._idle_monitor, name="idle-monitor", daemon=True).start()

    def stop(self) -> None:
        self.stopping.set()
        self.watcher.stop()
        self.jobs.close()

    def _warmup(self) -> None:
        engine.warmup()
        self.bus.publish("engine", engine.status())
        self.jobs.prewarm()  # después del motor: ffmpeg ya está preparado para los trabajadores

    def hold(self, seconds: float = 30) -> None:
        """Otra ventana está por conectarse: no apagarse mientras tanto."""
        self.hold_until = max(self.hold_until, time.monotonic() + seconds)

    def _idle_monitor(self) -> None:
        """Con --auto-exit: se apaga solo cuando cierras la ventana y no hay descargas."""
        started = idle_since = time.monotonic()
        while not self.stopping.wait(2):
            now = time.monotonic()
            if self.bus.count or self.jobs.active_count() or now < self.hold_until:
                idle_since = now
                continue
            grace = 30 if self.bus.ever_connected else 120
            if now - max(idle_since, started) > grace:
                log.info("Sin ventanas abiertas: cerrando %s", __app_name__)
                self.shutdown()
                return

    def shutdown(self) -> None:
        self.stopping.set()
        if self.httpd:
            threading.Thread(target=self.httpd.shutdown, daemon=True).start()

    def _clean_cache(self) -> None:
        for folder in (config.TMP_DIR, config.ZIP_DIR):
            for item in folder.glob("*"):
                try:
                    if item.is_dir():
                        shutil.rmtree(item, ignore_errors=True)
                    else:
                        item.unlink()
                except OSError:
                    pass

    # ── Eventos ──
    def _drives_changed(self, items: list[dict[str, Any]]) -> None:
        self.bus.publish("drives", items)

    def _job_finished(self, job) -> None:
        if job.status == "done":
            self.watcher.poke()  # refresca el espacio libre de la USB

    def _is_usb(self, path: str) -> bool:
        low = path.lower()
        return any(low.startswith(d["path"].lower()) for d in self.watcher.current)

    def hello(self) -> dict[str, Any]:
        return {
            "app": __app_name__,
            "version": __version__,
            "engine": engine.status(),
            "drives": self.watcher.current,
            "defaultDir": str(config.default_music_dir()),
            "platform": sys.platform,
            "jobs": self.jobs.snapshot(),
        }

    # ── Acciones de sistema ──
    def open_path(self, path: str, reveal: bool = False) -> None:
        target = Path(path)
        if reveal and target.is_file():
            if config.IS_WINDOWS:
                subprocess.Popen(["explorer", "/select,", str(target)])
                return
            target = target.parent
        if not target.exists():
            target = target.parent
        if not target.exists():
            raise ApiError("Esa carpeta ya no existe.")
        if config.IS_WINDOWS:
            os.startfile(str(target))  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])

    def pick_folder(self, initial: str | None) -> str | None:
        if not self._dialog_lock.acquire(blocking=False):
            raise ApiError("Ya hay un selector de carpetas abierto: búscalo en la barra de tareas.", 409)
        try:
            # En un proceso aparte: tkinter dentro del servidor podía colgar o tumbar la app.
            proc = subprocess.run(  # noqa: S603
                [procs.python_exe(), "-m", "crimson_drop.dialogs", "folder", str(initial or "")],
                cwd=str(config.ROOT_DIR), capture_output=True, timeout=900, creationflags=_NO_WINDOW, check=False,
            )
            out = proc.stdout.decode("utf-8", "replace").strip()
            if proc.returncode != 0 or not out:
                log.warning("Selector de carpetas: %s", proc.stderr.decode("utf-8", "replace")[-400:])
                raise ApiError("No se pudo abrir el selector de carpetas.")
            chosen = json.loads(out).get("path") or ""
            return chosen or None
        except subprocess.TimeoutExpired as exc:
            raise ApiError("El selector de carpetas se cerró por inactividad.") from exc
        except ValueError as exc:
            raise ApiError("No se pudo leer la carpeta elegida.") from exc
        finally:
            self._dialog_lock.release()

    @staticmethod
    def load_window() -> dict[str, Any] | None:
        try:
            data = json.loads(config.WINDOW_FILE.read_text("utf-8"))
            return data if isinstance(data, dict) else None
        except (OSError, ValueError):
            return None

    @staticmethod
    def save_window(params: dict[str, Any]) -> None:
        """Recuerda tamaño y posición de la ventana para abrirla igual la próxima vez."""
        try:
            data = {k: int(params[k]) for k in ("w", "h", "x", "y")}
        except (KeyError, TypeError, ValueError) as exc:
            raise ApiError("Datos de ventana inválidos.") from exc
        if not (200 <= data["w"] <= 20000 and 200 <= data["h"] <= 20000):
            raise ApiError("Tamaño de ventana inválido.")
        data["max"] = bool(params.get("max"))
        try:
            config.WINDOW_FILE.write_text(json.dumps(data), "utf-8")
        except OSError:
            pass

    def make_zip(self, ids: list[str]) -> dict[str, Any]:
        files: list[Path] = []
        for job_id in ids:
            job = self.jobs.get(job_id)
            if job and job.status == "done" and job.filepath and Path(job.filepath).is_file():
                files.append(Path(job.filepath))
        if not files:
            raise ApiError("No hay archivos terminados para empaquetar.")
        token = uuid.uuid4().hex
        name = time.strftime("Crimson_Drop_%Y-%m-%d_%H%M.zip")
        path = config.ZIP_DIR / f"{token}.zip"
        used: set[str] = set()
        # Sin compresión: MP3/MP4 ya están comprimidos, así el ZIP se crea casi al instante.
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
            for file in files:
                arc = f"Crimson Drop/{file.name}"
                n = 2
                while arc.lower() in used:
                    arc = f"Crimson Drop/{file.stem} ({n}){file.suffix}"
                    n += 1
                used.add(arc.lower())
                zf.write(file, arc)
        self._zips[token] = (path, name, time.time())
        return {"url": f"/api/zip/{token}", "name": name, "count": len(files)}

    def update_engine(self) -> dict[str, Any]:
        if not self._update_lock.acquire(blocking=False):
            raise ApiError("La actualización ya está en curso.", 409)
        try:
            proc = subprocess.run(
                [procs.python_exe(), "-m", "pip", "install", "-U", "--disable-pip-version-check", "yt-dlp[default]"],
                capture_output=True, text=True, timeout=300, creationflags=_NO_WINDOW, check=False,
            )
            if proc.returncode != 0:
                raise ApiError("No se pudo actualizar: " + (proc.stderr or proc.stdout).strip()[-300:])
            check = subprocess.run(
                [procs.python_exe(), "-c", "import yt_dlp.version as v; print(v.__version__)"],
                capture_output=True, text=True, timeout=60, creationflags=_NO_WINDOW, check=False,
            )
            latest = check.stdout.strip() or "?"
            current = engine.status().get("ytdlp")
            return {"version": latest, "restart": latest != current}
        finally:
            self._update_lock.release()


# ── HTTP ────────────────────────────────────────────────────────────────────────

Route = Callable[["Handler", dict[str, Any]], Any]
_ROUTES: dict[tuple[str, str], Route] = {}


def route(method: str, path: str):
    def deco(fn: Route) -> Route:
        _ROUTES[(method, path)] = fn
        return fn

    return deco


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "CrimsonDrop"
    sys_version = ""
    timeout = 120  # conexiones inactivas o de un cliente congelado no retienen hilos para siempre

    @property
    def app(self) -> App:
        return self.server.app  # type: ignore[attr-defined]

    def log_message(self, fmt: str, *args: Any) -> None:  # silencio en consola
        log.debug("%s - %s", self.address_string(), fmt % args)

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    # ── Núcleo ──
    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0].strip("[]").lower()
        return host in ("127.0.0.1", "localhost", "::1")

    def _dispatch(self, method: str) -> None:
        if not self._host_ok():
            self._send_json({"error": "Acceso denegado"}, 403)
            return
        path, _, query = self.path.partition("?")
        params = {k: v[-1] for k, v in urllib.parse.parse_qs(query).items()}

        if not path.startswith("/api/"):
            if method == "GET":
                self._static(path)
            else:
                self._send_json({"error": "Método no permitido"}, 405)
            return

        if method == "POST":
            if self.headers.get("X-Crimson") != "1":
                self._send_json({"error": "Solicitud no autorizada"}, 403)
                return
            try:
                params |= self._read_json()
            except ApiError as exc:
                self._send_json({"error": exc.message}, exc.status)
                return

        if method == "GET" and path == "/api/events":
            self._events()
            return
        if method == "GET" and path.startswith("/api/zip/"):
            self._send_zip(path.rsplit("/", 1)[-1])
            return

        handler = _ROUTES.get((method, path))
        if not handler:
            self._send_json({"error": "Ruta no encontrada"}, 404)
            return
        try:
            self._send_json(handler(self, params))
        except ApiError as exc:
            self._send_json({"error": exc.message}, exc.status)
        except Exception:  # noqa: BLE001
            log.exception("Error en %s %s", method, path)
            self._send_json({"error": "Error interno. Revisa .cache/crimson-drop.log"}, 500)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length > _MAX_BODY:
            raise ApiError("Solicitud demasiado grande.", 413)
        if not length:
            return {}
        try:
            data = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ApiError("JSON inválido.") from exc
        if not isinstance(data, dict):
            raise ApiError("JSON inválido.")
        return data

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data if data is not None else {"ok": True}, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    # ── Estáticos (con ETag para respuestas 304 instantáneas) ──
    def _static(self, path: str) -> None:
        rel = urllib.parse.unquote(path).lstrip("/") or "index.html"
        target = (config.STATIC_DIR / rel).resolve()
        if config.STATIC_DIR not in target.parents or not target.is_file():
            target = config.STATIC_DIR / "index.html" if "." not in rel.rsplit("/", 1)[-1] else None
            if target is None:
                self._send_json({"error": "No encontrado"}, 404)
                return
        stat = target.stat()
        etag = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"'
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", _MIME.get(target.suffix.lower(), "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("ETag", etag)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    # ── Eventos en vivo ──
    def _events(self) -> None:
        q = self.app.bus.subscribe()
        self.close_connection = True
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            self.connection.settimeout(30)  # una ventana congelada no bloquea este hilo
            self._sse([("hello", self.app.hello())])
            while not self.app.stopping.is_set():
                try:
                    batch = [q.get(timeout=_PING_EVERY)]
                except queue.Empty:
                    # Latido visible para la interfaz: si dejan de llegar, ella misma reconecta.
                    self._sse([("ping", {"t": int(time.time())})])
                    continue
                while len(batch) < 64:  # agrupa ráfagas en una sola escritura
                    try:
                        batch.append(q.get_nowait())
                    except queue.Empty:
                        break
                self._sse(batch)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            self.app.bus.unsubscribe(q)

    def _sse(self, events: list[tuple[str, Any]]) -> None:
        chunks = []
        for name, data in events:
            payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            chunks.append(f"event: {name}\ndata: {payload}\n\n")
        self.wfile.write("".join(chunks).encode("utf-8"))
        self.wfile.flush()

    def _send_zip(self, token: str) -> None:
        entry = self.app._zips.get(token)
        if not entry or not entry[0].is_file():
            self._send_json({"error": "El ZIP expiró. Vuelve a generarlo."}, 404)
            return
        path, name, _ = entry
        size = path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Length", str(size))
        self.send_header(
            "Content-Disposition",
            f"attachment; filename=\"{name}\"; filename*=UTF-8''{urllib.parse.quote(name)}",
        )
        self.end_headers()
        with path.open("rb") as fh:
            while chunk := fh.read(1024 * 1024):
                self.wfile.write(chunk)


# ── Rutas de la API ─────────────────────────────────────────────────────────────

def _ids(params: dict[str, Any]) -> list[str]:
    ids = params.get("ids") or []
    if not isinstance(ids, list):
        raise ApiError("Lista de ids inválida.")
    return [str(i) for i in ids][:2000]


@route("GET", "/api/ping")
def _ping(h: Handler, p: dict[str, Any]) -> Any:
    if p.get("hold"):
        h.app.hold()  # otra ventana viene en camino: no apagarse justo ahora
    return {"app": "crimson-drop", "version": __version__}


@route("GET", "/api/state")
def _state(h: Handler, p: dict[str, Any]) -> Any:
    return h.app.hello()


@route("GET", "/api/search")
def _search(h: Handler, p: dict[str, Any]) -> Any:
    try:
        limit = int(p.get("n") or 18)
    except ValueError:
        limit = 18
    return {"entries": bounded(engine.search, p.get("q", ""), limit, timeout=30)}


@route("POST", "/api/resolve")
def _resolve(h: Handler, p: dict[str, Any]) -> Any:
    return bounded(engine.resolve, str(p.get("url") or ""), playlist=bool(p.get("playlist")), timeout=45)


@route("POST", "/api/jobs")
def _submit(h: Handler, p: dict[str, Any]) -> Any:
    items = p.get("items") or []
    settings = p.get("settings") or {}
    if not isinstance(items, list) or not isinstance(settings, dict):
        raise ApiError("Datos inválidos.")
    return {"jobs": h.app.jobs.submit(items, settings)}


@route("POST", "/api/jobs/cancel")
def _cancel(h: Handler, p: dict[str, Any]) -> Any:
    h.app.jobs.cancel(_ids(p))
    return {"ok": True}


@route("POST", "/api/jobs/retry")
def _retry(h: Handler, p: dict[str, Any]) -> Any:
    h.app.jobs.retry(_ids(p))
    return {"ok": True}


@route("POST", "/api/jobs/clear")
def _clear(h: Handler, p: dict[str, Any]) -> Any:
    h.app.jobs.clear(_ids(p))
    return {"ok": True}


@route("POST", "/api/settings")
def _settings(h: Handler, p: dict[str, Any]) -> Any:
    if "parallel" in p:
        h.app.jobs.set_limit(p["parallel"])
    return {"parallel": h.app.jobs.limit}


@route("GET", "/api/drives")
def _drives(h: Handler, p: dict[str, Any]) -> Any:
    h.app.watcher.poke()  # el vigilante relee en segundo plano; nunca bloquea la respuesta
    return {"drives": h.app.watcher.current}


@route("POST", "/api/open")
def _open(h: Handler, p: dict[str, Any]) -> Any:
    path = str(p.get("path") or "")
    if not path:
        raise ApiError("Ruta vacía.")
    h.app.open_path(path, reveal=bool(p.get("reveal")))
    return {"ok": True}


@route("POST", "/api/pick-folder")
def _pick(h: Handler, p: dict[str, Any]) -> Any:
    return {"path": h.app.pick_folder(p.get("initial"))}


@route("POST", "/api/eject")
def _eject(h: Handler, p: dict[str, Any]) -> Any:
    drive = str(p.get("drive") or "")
    match = next((d for d in h.app.watcher.current if d["id"] == drive), None)
    if not match:
        raise ApiError("Esa unidad ya no está conectada.")
    if h.app.jobs.active_on(match["path"]):
        raise ApiError("Espera a que terminen las descargas antes de expulsar.", 409)
    ok = drives.eject(drive)
    h.app.watcher.poke()
    if not ok:
        raise ApiError("Windows no pudo expulsarla: cierra las ventanas que la estén usando y reintenta.", 409)
    return {"ok": True}


@route("POST", "/api/window")
def _window(h: Handler, p: dict[str, Any]) -> Any:
    h.app.save_window(p)
    return {"ok": True}


@route("POST", "/api/zip")
def _zip(h: Handler, p: dict[str, Any]) -> Any:
    return h.app.make_zip(_ids(p))


@route("POST", "/api/engine/update")
def _update(h: Handler, p: dict[str, Any]) -> Any:
    return h.app.update_engine()


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # en Windows permitiría dos servidores en el mismo puerto
    request_queue_size = 64

    def __init__(self, app: App, port: int):
        self.app = app
        super().__init__(("127.0.0.1", port), Handler)
        app.httpd = self

    def handle_error(self, request, client_address) -> None:
        # El navegador cierra conexiones keep-alive a menudo: no es un error real.
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionError, TimeoutError)):
            return
        log.exception("Error atendiendo a %s", client_address)
