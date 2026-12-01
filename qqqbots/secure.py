"""Abrir el panel desde fuera de casa con cifrado, usando Tailscale (una VPN gratuita entre tus propios dispositivos).

El programa sigue escuchando solo en este ordenador; `tailscale serve` publica una dirección https://….ts.net con su
certificado que solo ven tus dispositivos, y además el panel pide el código de acceso. Nada queda abierto a internet.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess

from . import config

log = logging.getLogger("qqqbots")
NAME_RE = re.compile(r"[a-z0-9-]{1,63}(?:\.[a-z0-9-]{1,63})*\.ts\.net")
PATHS = (r"C:\Program Files\Tailscale\tailscale.exe", "/Applications/Tailscale.app/Contents/MacOS/Tailscale", "/usr/bin/tailscale", "/usr/local/bin/tailscale")


class SecureError(Exception):
    """Con un mensaje para la persona."""


def cli() -> str | None:
    return shutil.which("tailscale") or next((p for p in PATHS if os.path.exists(p)), None)


def _run(args: list[str], timeout: float = 15) -> tuple[int, str]:
    exe = cli()
    if not exe:
        return 127, ""
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}  # sin ventana negra
    try:
        r = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL, **kw)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired as e:
        out = e.stdout or b""
        return 124, out.decode("utf-8", "replace") if isinstance(out, bytes) else out
    except OSError as e:
        return 126, str(e)


def target() -> str:
    return f"http://127.0.0.1:{config.DASHBOARD_PORT}"


def status(run=_run, found=cli) -> dict:
    """{"installed", "running", "name", "on", "url"}."""
    out = {"installed": bool(found()), "running": False, "name": None, "on": False, "url": None}
    if not out["installed"]:
        return out
    code, text = run(["status", "--json"])
    try:
        d = json.loads(text[text.index("{"):]) if code == 0 else {}
    except ValueError:
        d = {}
    out["running"] = d.get("BackendState") == "Running"
    name = str((d.get("Self") or {}).get("DNSName") or "").rstrip(".").lower()
    out["name"] = name if NAME_RE.fullmatch(name) else None
    if out["running"] and out["name"]:
        code, text = run(["serve", "status", "--json"])
        out["on"] = code == 0 and target() in text and config.SECURE_HOST == out["name"]
        out["url"] = f"https://{out['name']}" if out["on"] else None
    return out


def enable(run=_run, found=cli) -> dict:
    from . import remote
    s = status(run, found)
    if not s["installed"]:
        raise SecureError("Tailscale no está instalado en este ordenador.")
    if not s["running"] or not s["name"]:
        raise SecureError("Tailscale está instalado pero sin iniciar sesión: ábrelo y entra con tu cuenta.")
    code, text = run(["serve", "--bg", "--https=443", target()], 25)
    if code != 0:
        link = re.search(r"https://login\.tailscale\.com/\S+", text)
        if link:
            raise SecureError(f"Falta un permiso en tu cuenta de Tailscale (activar HTTPS). Ábrelo en el navegador, acepta y vuelve a probar: {link[0]}")
        raise SecureError("Tailscale no pudo publicar el panel: " + " ".join(text.split())[:200])
    vals = {"SECURE_HOST": s["name"]}
    if not config.PANEL_TOKEN:
        vals["PANEL_TOKEN"] = remote.new_token()
    config.save_env(vals)
    log.info("Acceso seguro activado con Tailscale")
    return status(run, found)


def disable(run=_run, found=cli) -> dict:
    config.save_env({"SECURE_HOST": ""})  # aunque Tailscale falle, el panel ya no acepta esa dirección
    if found():
        run(["serve", "--https=443", "off"], 25)
    return status(run, found)
