"""Punto de entrada: `python -m crimson_drop`.

Arranca el servidor local y abre la interfaz en una ventana propia (modo aplicación de
Edge o Chrome, sin pestañas ni barra de direcciones). Si ya estaba abierta, solo la enfoca.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __app_name__, __version__, config
from .server import App, Server


def _setup_logging(verbose: bool) -> None:
    config.ensure_dirs()
    # Con pythonw no hay consola: stdout/stderr son None y cualquier print rompería.
    if sys.stdout is None or sys.stderr is None:
        sink = open(config.LOG_FILE.with_suffix(".out"), "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        sys.stdout = sys.stdout or sink
        sys.stderr = sys.stderr or sink
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # consolas cp1252 no rompen con emojis/acentos
        except (AttributeError, ValueError):
            pass
    handlers: list[logging.Handler] = [
        RotatingFileHandler(config.LOG_FILE, maxBytes=1_000_000, backupCount=2, encoding="utf-8"),
    ]
    if sys.stderr and sys.stderr.isatty():
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=handlers,
    )


def _already_running(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=0.6) as resp:
            return json.load(resp).get("app") == "crimson-drop"
    except Exception:
        return False


def _browser_candidates() -> list[str]:
    if config.IS_WINDOWS:
        roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        rel = [
            r"Microsoft\Edge\Application\msedge.exe",
            r"Google\Chrome\Application\chrome.exe",
            r"BraveSoftware\Brave-Browser\Application\brave.exe",
        ]
        return [str(Path(r) / p) for p in rel for r in roots if r and (Path(r) / p).is_file()]
    if sys.platform == "darwin":
        apps = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        ]
        return [a for a in apps if Path(a).exists()]
    names = ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "brave-browser")
    return [p for p in (shutil.which(n) for n in names) if p]


def open_window(url: str) -> None:
    """Abre la app en una ventana dedicada; si no hay navegador Chromium, en una pestaña."""
    for exe in _browser_candidates():
        try:
            subprocess.Popen(
                [exe, f"--app={url}", "--window-size=1380,900", "--no-default-browser-check"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            return
        except OSError:
            continue
    webbrowser.open(url)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="crimson_drop", description=f"{__app_name__} {__version__}")
    parser.add_argument("--port", type=int, default=config.DEFAULT_PORT, help="puerto local (8765)")
    parser.add_argument("--no-window", action="store_true", help="no abrir la ventana automáticamente")
    parser.add_argument("--auto-exit", action="store_true", help="cerrar el servidor al cerrar la ventana")
    parser.add_argument("--verbose", action="store_true", help="registro detallado")
    args = parser.parse_args(argv)

    _setup_logging(args.verbose)
    log = logging.getLogger("crimson")

    if _already_running(args.port):
        url = f"http://127.0.0.1:{args.port}/"
        print(f"{__app_name__} ya está abierto en {url}")
        if not args.no_window:
            open_window(url)
        return 0

    app = App(args.port, auto_exit=args.auto_exit)
    try:
        server = Server(app, args.port)
    except OSError:
        server = Server(app, 0)  # puerto ocupado por otro programa: usa uno libre
    port = server.server_address[1]
    app.port = port
    url = f"http://127.0.0.1:{port}/"

    app.start()
    if not args.no_window:
        threading.Timer(0.05, open_window, (url,)).start()

    print(f"\n  {__app_name__} {__version__} en {url}\n  Ctrl+C para salir.\n", flush=True)
    log.info("Servidor iniciado en %s", url)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        app.stop()
        server.server_close()
        log.info("Servidor detenido")
    return 0


if __name__ == "__main__":
    sys.exit(main())
