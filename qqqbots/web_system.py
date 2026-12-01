"""Actualizar el programa, cerrarlo y abrir el panel desde fuera de casa. Todo solo desde el ordenador donde corre.

    GET  /api/v2/update               estado (versión, vuelta atrás disponible)     POST /api/v2/update/check
    POST /api/v2/update/apply {version}   POST /api/v2/update/rollback
    POST /api/v2/shutdown {force}
    GET  /api/v2/secure   POST /api/v2/secure {on}   POST /api/v2/secure/send
"""
from __future__ import annotations

import json
import os
import threading

from fastapi import Body, FastAPI, HTTPException, Request

from . import backup, config, remote, secure, updater

_last: dict = {}
_lock = threading.Lock()


def _exit_soon(code: int) -> None:
    threading.Timer(1.5, os._exit, [code]).start()


def register(app: FastAPI, st) -> None:
    def only_here(request: Request) -> None:
        if not remote.local_request(request):
            raise HTTPException(403, "Esto solo se puede hacer desde el ordenador donde corre el programa.")

    def market_open() -> bool:
        return bool((json.loads(st("system").get_meta("health") or "null") or {}).get("is_open"))

    def quiet() -> None:
        """No se toca el programa con la bolsa abierta ni con algo comprado."""
        from .connections import open_positions
        if market_open():
            raise HTTPException(409, "La bolsa está abierta: espera al cierre para cambiar de versión.")
        if open_positions(st):
            raise HTTPException(409, "Hay una operación abierta: espera a que se cierre para cambiar de versión.")

    # ------------------------------------------------------------------ actualizar
    def supervised() -> bool:
        return os.environ.get("QQQBOTS_SUPERVISED") == "1"

    @app.get("/api/v2/update")
    def update_state():
        s = updater.state()
        return {"current": updater.current(), "blocked": updater.blocked(), "rollback": updater.can_rollback(), "supervised": supervised(),
                "state": {k: s.get(k) for k in ("state", "from", "to", "at", "why")} if s else None, "found": _last.get("info")}

    @app.post("/api/v2/update/check")
    def update_check(request: Request):
        only_here(request)
        try:
            info = updater.check()
        except updater.UpdateError as e:
            raise HTTPException(400, str(e)) from None
        _last["info"] = {k: info[k] for k in ("current", "latest", "newer", "notes", "published")}
        _last["full"] = info
        return _last["info"]

    @app.post("/api/v2/update/apply")
    def update_apply(request: Request, body: dict = Body(...)):
        only_here(request)
        info = _last.get("full")
        if not info or body.get("version") != info["latest"]:  # solo la que se ha enseñado
            raise HTTPException(409, "Vuelve a buscar actualizaciones antes de instalar.")
        quiet()
        if not _lock.acquire(blocking=False):
            raise HTTPException(409, "Ya se está actualizando.")
        try:
            updater.apply(info)
        except updater.UpdateError as e:
            raise HTTPException(400, str(e)) from None
        finally:
            _lock.release()
        st("system").event("system", "cmd", f"actualizado a la versión {info['latest']} (desde la {info['current']})")
        if supervised():
            _exit_soon(backup.RESTART_CODE)
        return {"ok": True, "restarting": supervised()}

    @app.post("/api/v2/update/rollback")
    def update_rollback(request: Request):
        only_here(request)
        quiet()
        try:
            v = updater.rollback("pedido desde el panel")
        except updater.UpdateError as e:
            raise HTTPException(400, str(e)) from None
        st("system").event("system", "cmd", f"vuelta a la versión {v}")
        if supervised():
            _exit_soon(backup.RESTART_CODE)
        return {"ok": True, "version": v, "restarting": supervised()}

    # ------------------------------------------------------------------ cerrar el programa
    @app.post("/api/v2/shutdown")
    def shutdown(request: Request, body: dict = Body(...)):
        only_here(request)
        from .connections import open_positions
        busy = open_positions(st)
        if busy and not body.get("force"):
            raise HTTPException(409, "Hay operaciones abiertas: con el programa cerrado nadie vigila sus stops.")
        st("system").event("system", "cmd", "programa cerrado desde el panel")
        _exit_soon(0)
        return {"ok": True}

    # ------------------------------------------------------------------ desde fuera de casa
    @app.get("/api/v2/secure")
    def secure_state(request: Request):
        if not remote.local_request(request):
            return {"local": False}
        return {"local": True, **secure.status(), "token": config.PANEL_TOKEN if config.SECURE_HOST else None}

    @app.post("/api/v2/secure")
    def secure_set(request: Request, body: dict = Body(...)):
        only_here(request)
        try:
            s = secure.enable() if body.get("on") else secure.disable()
        except secure.SecureError as e:
            raise HTTPException(400, str(e)) from None
        st("system").event("system", "cmd", "acceso seguro " + ("activado" if body.get("on") else "desactivado"))
        return {"local": True, **s, "token": config.PANEL_TOKEN if config.SECURE_HOST else None}

    @app.post("/api/v2/secure/send")
    def secure_send(request: Request):
        """Manda la dirección (nunca el código) por los avisos que ya tengas conectados."""
        only_here(request)
        if not config.SECURE_HOST:
            raise HTTPException(400, "Activa primero el acceso seguro.")
        from . import alerts
        from .telegram import Telegram
        tg = Telegram()
        if not tg.enabled and not config.DISCORD_WEBHOOK_URL and not config.NTFY_TOPIC and not alerts.email_ready():
            raise HTTPException(400, "Conecta Telegram, Discord, push o correo para recibirlo.")
        tg.send(f"🔗 Tu panel de Paper Desk: https://{config.SECURE_HOST}\nAbre Tailscale en el móvil y entra con tu código de acceso.")
        tg.flush(10)
        return {"ok": True}
