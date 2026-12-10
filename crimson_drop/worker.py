"""Proceso trabajador: `python -m crimson_drop.worker`.

Descarga UNA pista y le cuenta su avance al servidor por stdout, un JSON por línea:
  {"ev": "ready"}                       motor cargado, esperando trabajo por stdin
  {"ev": "update", "progress": 0.4, ...} cambios de la pista
  {"ev": "done", "filepath": ..., "size": ..., "existed": false, "note": null}
  {"ev": "error", "message": "...", "kind": "unavailable|transient|fatal"}

El servidor mantiene uno de reserva ya cargado, así cada descarga arranca al instante.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading


def main() -> int:
    # El canal con el servidor es una copia del stdout real; cualquier print accidental
    # (de una librería) va a stderr y no puede corromper los mensajes.
    channel = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")
    lock = threading.Lock()

    def send(ev: str, **data) -> None:
        line = json.dumps({"ev": ev, **data}, ensure_ascii=False, default=str) + "\n"
        with lock:
            channel.write(line.encode("utf-8"))

    from . import config, downloader, engine

    config.ffmpeg_location()
    config.js_runtimes()
    send("ready")

    raw = sys.stdin.buffer.readline()
    if not raw.strip():
        return 0
    spec = json.loads(raw)
    try:
        result = downloader.run(spec, send)
        send("done", **result)
    except downloader.Failure as exc:
        send("error", message=exc.message, kind=exc.kind)
    except Exception as exc:  # noqa: BLE001
        logging.getLogger("crimson").info("Fallo en %s: %s", spec.get("url"), exc)
        send("error", message=engine.friendly_error(exc), kind=engine.classify(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
