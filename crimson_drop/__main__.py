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
        # hold=1: la instancia abierta espera a esta nueva ventana en vez de apagarse justo ahora.
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping?hold=1", timeout=1.5) as resp:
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


def _screen() -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]] | None:
    """(área de trabajo de la pantalla principal, escritorio virtual) en píxeles lógicos."""
    if not config.IS_WINDOWS:
        return None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    rect = wintypes.RECT()
    if not user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):  # SPI_GETWORKAREA
        return None
    work = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
    virtual = tuple(user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))  # escritorio con todos los monitores
    return work, virtual  # type: ignore[return-value]


def window_geometry(saved: dict | None, screen=None) -> list[str]:
    """Tamaño y posición de la ventana: la última que usaste, o una que quepa en tu pantalla."""
    screen = screen if screen is not None else _screen()
    if not screen:
        return ["--window-size=1380,900"]
    (wx, wy, ww, wh), (vx, vy, vw, vh) = screen
    w = max(min(1380, int(ww * 0.92)), min(480, ww))
    h = max(min(900, int(wh * 0.92)), min(520, wh))
    x, y = wx + (ww - w) // 2, wy + (wh - h) // 2
    maximized = False
    if saved:
        try:
            w = min(max(int(saved["w"]), 360), vw)
            h = min(max(int(saved["h"]), 400), vh)
            # Que al menos un buen trozo quede visible aunque hayas desconectado un monitor.
            x = min(max(int(saved["x"]), vx - w + 160), vx + vw - 160)
            y = min(max(int(saved["y"]), vy), vy + vh - 120)
            maximized = bool(saved.get("max"))
        except (KeyError, TypeError, ValueError):
            pass
    args = [f"--window-size={w},{h}", f"--window-position={x},{y}"]
    if maximized:
        args.append("--start-maximized")
    return args


def open_window(url: str) -> None:
    """Abre la app en una ventana dedicada; si no hay navegador Chromium, en una pestaña."""
    geometry = window_geometry(App.load_window())
    app_url = f"{url}?app=1"  # la página sabe que es la ventana propia y recuerda su tamaño
    for exe in _browser_candidates():
        try:
            subprocess.Popen(
                [exe, f"--app={app_url}", *geometry, "--no-default-browser-check"],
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
