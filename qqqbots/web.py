"""Panel web (FastAPI): sirve el panel y las rutas comunes (capital, pausa, cerrar, exportar).
Las vistas de los bots están en web_noise.py (resumen, bot, ajustes, simulación) y web_custom.py (creador de bots)."""
from __future__ import annotations

import csv
import io
from datetime import datetime
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import config
from .store import Store

STATIC = Path(__file__).parent / "static"
# en la demo no se toca nada de fuera: ni cuentas, ni el arranque de Windows, ni la red
DEMO_OFF = ("/api/v2/setup", "/api/v2/alerts", "/api/v2/remote", "/api/v2/autostart", "/api/v2/backups", "/api/v2/backup", "/api/v2/hook", "/api/v2/events",
            "/api/v2/reports/send", "/api/v2/demo", "/api/v2/update", "/api/v2/broker", "/api/v2/secure", "/api/v2/shutdown")


def is_bot_mode(mode: str | None) -> bool:
    """Los bots que operan en la cuenta paper: los fijos (strategies.py) y los creados desde el panel."""
    from . import custom_bots as CB
    from .noise_live import SPECS
    return mode in SPECS or CB.exists(mode)


def check_capital(v) -> float:
    """Capital válido, o 400 con un mensaje claro (nunca se cambia en silencio por otra cosa)."""
    import math
    try:
        x = float(v)
    except (TypeError, ValueError):
        x = math.nan
    if isinstance(v, bool) or not math.isfinite(x) or not 10 <= x <= 1_000_000:
        raise HTTPException(400, "El capital tiene que ser un número entre $10 y $1.000.000.")
    return round(x, 2)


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

    from . import remote
    from .remote import bind_host
    app.state.bind_host = bind_host()

    @app.middleware("http")
    async def no_cache(request, call_next):
        # El panel guarda claves y da órdenes: solo acepta cambios desde su propia página. Una web cualquiera
        # abierta en el navegador no puede mandarle nada (Origin ajeno), ni a través de otro nombre (Host ajeno).
        # Otros dispositivos (móvil) solo con el acceso remoto activado y el código de acceso (cookie).
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()
        path = request.url.path
        if config.DEMO:
            from . import demo
            demo.touch()
            if request.method != "GET" and path.startswith(DEMO_OFF):
                from fastapi.responses import JSONResponse
                return JSONResponse({"detail": "Esto es la demo: aquí no se cambia nada de este ordenador ni se conecta ninguna cuenta."}, status_code=409)
        if path.startswith("/api/v2/hook/") and request.method == "POST":
            return await call_next(request)  # señales de TradingView: llegan de fuera y exigen la clave secreta
        client = request.client.host if request.client else ""
        via = remote.via_secure(request)  # por Tailscale (https): siempre con el código
        if remote.is_local(client) and not via:
            if host not in ("127.0.0.1", "localhost", "::1"):
                return Response("Host no permitido", status_code=403)
        else:
            if not (config.PANEL_TOKEN and (via or config.REMOTE_ACCESS)):
                return Response("Acceso desde otros dispositivos desactivado (Ajustes del panel)", status_code=403)
            if not remote.token_ok(request.cookies.get(remote.COOKIE)) and path != "/login":
                from fastapi.responses import HTMLResponse
                if path.startswith("/api/") or path.startswith("/static/"):
                    return Response("Falta el código de acceso", status_code=401)
                return HTMLResponse(remote.login_page(), status_code=401)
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
    from .web_product import register as register_product
    register_product(app, st)
    from .web_summary import register as register_summary
    register_summary(app, st)
    from .web_history import register as register_history
    register_history(app, st)
    from .web_extra import register as register_extra
    register_extra(app, st)
    from .web_risk import register as register_risk
    register_risk(app, st)
    from .web_more import register as register_more
    register_more(app, st)
    from .web_system import register as register_system
    register_system(app, st)
    from .brokers import register as register_brokers
    register_brokers(app, st)

    @app.get("/login")
    def login_get(request: Request, t: str | None = None):
        from fastapi.responses import HTMLResponse, RedirectResponse
        if remote.local_request(request) or remote.token_ok(request.cookies.get(remote.COOKIE)):
            return RedirectResponse("/", status_code=303)
        if t:
            return _login(request, t)
        return HTMLResponse(remote.login_page())

    @app.post("/login")
    async def login_post(request: Request):
        from urllib.parse import parse_qs
        body = (await request.body())[:2000].decode("utf-8", "replace")
        t = (parse_qs(body).get("t") or [""])[0]
        return _login(request, t)

    def _login(request: Request, t: str):
        from fastapi.responses import HTMLResponse, RedirectResponse
        client = remote.who(request)
        if remote.throttled(client):
            return HTMLResponse(remote.login_page("Demasiados intentos. Espera unos minutos."), status_code=429)
        if not remote.token_ok(t.strip()):
            remote.failed(client)
            return HTMLResponse(remote.login_page("Código incorrecto."), status_code=401)
        r = RedirectResponse("/", status_code=303)
        r.set_cookie(remote.COOKIE, config.PANEL_TOKEN, max_age=30 * 86400, httponly=True, samesite="strict", path="/", secure=remote.via_secure(request))
        return r

    @app.get("/sw.js")
    def service_worker():
        # el service worker tiene que servirse desde la raíz para controlar todo el panel (app instalable)
        return FileResponse(STATIC / "sw.js", media_type="text/javascript", headers={"Service-Worker-Allowed": "/"})

    def engine_state() -> str:
        """"parado" (sin señales de vida), "cerrado" (en marcha, mercado cerrado) o "abierto" (puede vender ya)."""
        import json
        try:
            h = json.loads(st("system").get_meta("health") or "{}")
            age = (datetime.now(config.ET) - datetime.fromisoformat(h["updated"])).total_seconds()
        except (ValueError, KeyError, TypeError):
            return "parado"
        if age > 90 or h.get("state") == "setup":
            return "parado"
        return "abierto" if h.get("is_open") else "cerrado"

    def ask_sell(s: Store, cmd: str, arg: str = "") -> dict:
        """Pide vender y dice la verdad: "nada" (no hay posición), "parado" / "cerrado" (no se ha podido pedir) o
        "enviada" (la orden está en el programa: el resultado se mira en /api/control/{mode}/{id})."""
        pos = s.open_trades() or any((v or {}).get("position") for v in s.statuses().values())
        if not pos:
            return {"sale": "nada"}
        state = engine_state()
        if state != "abierto":  # no se deja en cola: se vendería más tarde, por sorpresa
            return {"sale": state}
        return {"sale": "enviada", "command": s.push_command(cmd, arg, src="panel")}

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail": "El programa ha fallado al hacer esto. Los detalles están en Ajustes → Programa."},
                            status_code=500)

    def bot_store(mode: str | None) -> Store:
        if mode == "system":
            raise HTTPException(400, "mode")
        return st(mode)

    @app.post("/api/desk")
    def set_desk(patch: dict = Body(...), mode: str | None = None):
        s = bot_store(mode)
        patch = {k: v for k, v in patch.items() if k in ("paused", "compound", "capital", "signals_only", "max_loss_day", "max_loss_week",
                                                             "max_loss_month")}
        if "signals_only" in patch and bool(patch["signals_only"]) != s.get_desk().signals_only:
            if any((v or {}).get("position") for v in s.statuses().values()) or s.open_trades():
                raise HTTPException(409, "Tiene una operación abierta: espera a que se cierre para cambiar el modo.")
        if "capital" in patch:
            patch["capital"] = check_capital(patch["capital"])
        try:
            new = s.update_desk(patch)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        s.event("desk", "cmd", f"ajustes cambiados desde el panel: {patch}")
        return new.to_dict()

    @app.post("/api/control")
    def control(body: dict = Body(...), mode: str | None = None):
        s = bot_store(mode)
        action = body.get("action")
        out: dict = {}
        if action == "pause":
            s.update_desk({"paused": True})
            s.event("desk", "cmd", "pausa (panel)")
        elif action == "resume":
            s.update_desk({"paused": False})
            s.event("desk", "cmd", "reanudar (panel)")
        elif action == "flatten":
            s.update_desk({"paused": True})
            out = ask_sell(s, "flatten")
        elif action == "close":
            bot = body.get("bot")
            if bot != bot_name(s.mode):
                raise HTTPException(404)
            out = ask_sell(s, "close", bot)
        else:
            raise HTTPException(400, "action")
        return {"ok": True, "settings": s.get_desk().to_dict(), **out}

    @app.get("/api/control/{mode}/{cid}")
    def control_result(mode: str, cid: int):
        c = bot_store(mode).command(cid)
        if not c:
            raise HTTPException(404, "No existe esa orden.")
        return {"done": bool(c["done"]), "result": c["result"]}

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
