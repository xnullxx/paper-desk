"""Arrancar Paper Desk como una aplicación: en segundo plano, sin ventana negra, y abrir el panel en el navegador."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from . import config


def url(path: str = "/") -> str:
    return f"http://127.0.0.1:{config.DASHBOARD_PORT}{path}"


def alive(get=None) -> bool:
    """¿Está ya en marcha? (y es Paper Desk, no otra cosa en ese puerto)."""
    import requests
    try:
        r = (get or requests.get)(url("/api/v2/version"), timeout=3)
        return r.status_code == 200 and "version" in r.json() and not r.json().get("demo")
    except Exception:  # noqa: BLE001
        return False


def python() -> str:
    """El Python con consola (pythonw no tiene salida y algunas librerías la necesitan)."""
    p = Path(sys.executable)
    c = p.with_name("python.exe")
    return str(c) if p.name.lower() == "pythonw.exe" and c.exists() else str(p)


def start(popen=subprocess.Popen) -> None:
    kw = {"creationflags": 0x08000000 | 0x00000200} if os.name == "nt" else {"start_new_session": True}  # sin ventana, en su grupo
    popen([python(), "-m", "qqqbots", "supervise"], cwd=config.ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)


def launch(wait: float = 90, opener=None, is_alive=alive, do_start=start, sleep=time.sleep) -> int:
    import webbrowser
    opener = opener or webbrowser.open
    if not is_alive():
        do_start()
        end = time.monotonic() + wait
        while not is_alive():
            if time.monotonic() > end:
                message("Paper Desk no ha arrancado. Mira el registro en qqqbots_data\\logs, dentro de la carpeta del programa.")
                return 1
            sleep(1)
    opener(url())
    return 0


def stop(post=None, wait: float = 5) -> int:
    import requests
    if not alive():  # parado, o esperando para volver a arrancar: que el supervisor (si lo hay) se cierre
        from .supervisor import stop_file
        stop_file().write_text("1", encoding="utf-8")
        time.sleep(wait)
        stop_file().unlink(missing_ok=True)
        return 0
    try:
        r = (post or requests.post)(url("/api/v2/shutdown"), json={}, timeout=10)
    except Exception:  # noqa: BLE001
        return 1
    if r.status_code == 409:
        message("Hay operaciones abiertas: con el programa cerrado nadie vigila sus stops. Ciérralas antes, o cierra el programa desde el panel (Ajustes, Programa).")
        return 2
    return 0 if r.status_code == 200 else 1


def message(text: str) -> None:
    """Un aviso que se vea aunque no haya consola."""
    if os.name == "nt" and Path(sys.executable).name.lower() == "pythonw.exe":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Paper Desk", 0x30)
    else:
        print(text)
