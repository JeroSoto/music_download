"""Diálogos nativos en un proceso aparte: `python -m crimson_drop.dialogs folder <inicial>`.

tkinter no es seguro entre hilos: abrirlo dentro del servidor podía tumbar la app entera.
En su propio proceso, lo peor que puede pasar es que se cierre el diálogo.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def pick_folder(initial: str) -> str:
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    root.update()
    start = initial if initial and Path(initial).exists() else str(Path.home())
    chosen = filedialog.askdirectory(parent=root, initialdir=start, title="Elige dónde guardar tu música",
                                     mustexist=True)
    root.destroy()
    return str(Path(chosen)) if chosen else ""


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] != "folder":
        return 2
    path = pick_folder(argv[2] if len(argv) > 2 else "")
    sys.stdout.write(json.dumps({"path": path}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
