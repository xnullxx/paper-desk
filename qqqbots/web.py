"""Panel web (FastAPI): sirve el panel y las rutas comunes (capital, pausa, cerrar, exportar).
Las vistas de los bots están en web_noise.py (resumen, bot, ajustes, simulación) y web_custom.py (creador de bots)."""
from __future__ import annotations

import csv
import io
from datetime import datetime
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import config
from .store import Store

STATIC = Path(__file__).parent / "static"


def is_bot_mode(mode: str | None) -> bool:
    """Los bots que operan en la cuenta paper: los fijos (strategies.py) y los creados desde el panel."""
    from . import custom_bots as CB
    from .noise_live import SPECS
    return mode in SPECS or CB.exists(mode)


def bot_name(mode: str) -> str | None:
    from .noise_live import SPECS
    if mode in SPECS:
        return SPECS[mode]["name"]
    from . import custom_bots as CB
    b = CB.get(mode)
    return b["name"] if b else None


def create_app() -> FastAPI:
    app = FastAPI(title="Paper Desk")
    stores: dict[str, Store] = {}

    def st(mode: str | None) -> Store:
        from .noise_live import FIRST
        mode = mode or FIRST
        if mode != "system" and not is_bot_mode(mode):
            raise HTTPException(400, "mode")
        if mode not in stores:
            stores[mode] = Store(mode)
        return stores[mode]

    loopback = config.DASHBOARD_HOST in ("127.0.0.1", "localhost", "::1")

    @app.middleware("http")
    async def no_cache(request, call_next):
        # El panel guarda claves y da órdenes: solo acepta cambios desde su propia página. Una web cualquiera
        # abierta en el navegador no puede mandarle nada (Origin ajeno), ni a través de otro nombre (Host ajeno).
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if request.url.path.startswith("/api/v2/hook/") and request.method == "POST":
            return await call_next(request)  # señales de TradingView: llegan de fuera y exigen la clave secreta
        if loopback and host not in ("127.0.0.1", "localhost", "::1"):
            return Response("Host no permitido", status_code=403)
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            origin = request.headers.get("origin")
            if origin and origin.split("://", 1)[-1].lower() != (request.headers.get("host") or "").lower():
                return Response("Origen no permitido", status_code=403)
        # que el navegador recoja siempre la última versión del panel
        resp = await call_next(request)
        resp.headers["Cache-Control"] = "no-cache, must-revalidate"
        return resp

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def index():
        """La página del panel, con la versión de cada archivo en su dirección (?v=…): tras una actualización el
        navegador descarga siempre los archivos nuevos en vez de usar copias guardadas."""
        import re

        from fastapi.responses import HTMLResponse
        html = (STATIC / "index.html").read_text(encoding="utf-8")

        def stamp(m):
            f = STATIC / m.group(2)
            try:
                st_ = f.stat()
                v = f"{int(st_.st_mtime)}{st_.st_size}"
            except OSError:
                v = "0"
            return f'{m.group(1)}/static/{m.group(2)}?v={v}"'

        html = re.sub(r'((?:src|href)=")/static/([\w./-]+\.(?:js|css))"', stamp, html)
        return HTMLResponse(html)

    from .web_noise import register
    register(app, st)
    from .web_custom import register as register_custom
    register_custom(app, st)
    from .connections import register as register_connections
    register_connections(app, st)
    from .web_ops import register as register_ops
    register_ops(app, st)
    from .web_hook import register as register_hook
    register_hook(app, st)
    from .web_research import register as register_research
    register_research(app, st)

    def bot_store(mode: str | None) -> Store:
        if mode == "system":
            raise HTTPException(400, "mode")
        return st(mode)

    @app.post("/api/desk")
    def set_desk(patch: dict = Body(...), mode: str | None = None):
        s = bot_store(mode)
        patch = {k: v for k, v in patch.items() if k in ("paused", "compound", "capital", "signals_only")}
        if "signals_only" in patch and bool(patch["signals_only"]) != s.get_desk().signals_only:
            if any((v or {}).get("position") for v in s.statuses().values()) or s.open_trades():
                raise HTTPException(409, "Tiene una operación abierta: espera a que se cierre para cambiar el modo.")
        new = s.update_desk(patch)
        s.event("desk", "cmd", f"ajustes cambiados desde el panel: {patch}")
        return new.to_dict()

    @app.post("/api/control")
    def control(body: dict = Body(...), mode: str | None = None):
        s = bot_store(mode)
        action = body.get("action")
        if action == "pause":
            s.update_desk({"paused": True})
            s.event("desk", "cmd", "pausa (panel)")
        elif action == "resume":
            s.update_desk({"paused": False})
            s.event("desk", "cmd", "reanudar (panel)")
        elif action == "flatten":
            s.update_desk({"paused": True})
            s.push_command("flatten", src="panel")
        elif action == "close":
            bot = body.get("bot")
            if bot != bot_name(s.mode):
                raise HTTPException(404)
            s.push_command("close", bot, src="panel")
        else:
            raise HTTPException(400, "action")
        return {"ok": True, "settings": s.get_desk().to_dict()}

    @app.get("/api/export/trades.csv")
    def export(mode: str | None = None, range: str = "all"):
        s = bot_store(mode)
        rows = s.trades()
        buf = io.StringIO()
        if rows:
            w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        name = f"operaciones_{s.mode}_{datetime.now(config.ET).date().isoformat()}.csv"
        return Response(buf.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    return app
