"""Centro de avisos, simulaciones guardadas y restaurar copias desde el panel.

    GET  /api/v2/notices                 avisos, operaciones y cambios de todos los bots, lo más reciente primero
    GET  /api/v2/sims                    simulaciones guardadas (sin las reglas)
    POST /api/v2/sims                    guardar una
    GET  /api/v2/sims/{id}               una, con sus reglas
    POST /api/v2/sims/{id}/delete
    GET  /api/v2/backups                 copias de seguridad
    POST /api/v2/backups/restore         {folder}: se restaura al reiniciar el programa (lo hace el supervisor)
"""
from __future__ import annotations

import json
import math
import os
import threading
import uuid
from datetime import datetime, timedelta

from fastapi import Body, FastAPI, HTTPException, Request

from . import config

MAX_SIMS = 60
MAX_POINTS = 300
SIM_STATS = ("pnl", "pct", "final", "n", "win_rate", "pf", "max_dd_pct", "sharpe", "annual_pct", "months_pos", "months", "bench_pct", "prob_loss")
_lock = threading.Lock()


# ============================================================================= avisos

FIELDS = {"capital": "capital inicial", "compound": "reinvertir", "signals_only": "solo avisar", "paused": "en pausa", "name": "nombre", "color": "color",
          "rules": "reglas", "max_daily_loss": "pérdida máxima del día", "max_exposure": "dinero invertido a la vez", "server_stops": "stop en Alpaca"}
RESULTS = {"closed": "vendido", "no open position": "no había posición"}


def human(text: str) -> str:
    """Los apuntes del registro, para leerlos: sin diccionarios de Python ni nombres internos."""
    import ast
    import re
    m = re.fullmatch(r"(ajustes cambiados|límites de la cuenta cambiados) desde el panel: (\{.*\})", text)
    if m:
        try:
            d = ast.literal_eval(m.group(2))
        except (ValueError, SyntaxError):
            return f"{m.group(1)} desde el panel"
        val = lambda k, v: ("sí" if v else "no") if isinstance(v, bool) else ("sin límite" if k.startswith("max_") and not v else f"${v:,.0f}" if isinstance(v, (int, float)) else str(v))  # noqa: E731
        return m.group(1) + ": " + ", ".join(f"{FIELDS.get(k, k)} {val(k, v)}" for k, v in d.items())
    m = re.fullmatch(r"bot guardado desde el panel \((.*)\)", text)
    if m:
        return "bot guardado: " + ", ".join(FIELDS.get(x, x) for x in m.group(1).split(", "))
    m = re.fullmatch(r"(flatten|close)\w* \((\w+)\): (.*)", text)
    if m:
        res = "el mercado estaba cerrado" if m.group(3).startswith("market closed") else RESULTS.get(m.group(3), m.group(3))
        return f"{'vender y pausar' if m.group(1) == 'flatten' else 'vender'} ({m.group(2)}): {res}"
    if text.startswith("estrategia cambiada desde el panel"):
        return "estrategia cambiada desde el panel"
    return text


def notices(st, now: datetime, days: int = 30, limit: int = 200) -> list[dict]:
    from .telegram import REASONS
    from .web import bot_name
    from .web_product import _modes
    since = (now - timedelta(days=days)).isoformat()
    out = []
    kinds = {"alert": "problem", "cmd": "change", "signal": "signal"}
    for m in ["system", *_modes(st)]:
        s, name = st(m), None if m == "system" else bot_name(m)
        for e in s.events(120):
            if e["kind"] in kinds and e["ts"] >= since:
                out.append({"id": f"{m}:e{e['id']}", "ts": e["ts"], "kind": kinds[e["kind"]], "mode": None if m == "system" else m,
                            "name": name, "text": e["text"] if e["kind"] == "alert" else human(e["text"])})
        if name is None:
            continue
        for t in s.trades():
            if t["bot"] != name:
                continue
            base = {"kind": "trade", "mode": m, "name": name, "contract": t["contract"], "qty": t["qty"], "virtual": t.get("kind") == "virtual"}
            if (t["buy_time"] or "") >= since:
                out.append({**base, "id": f"{m}:b{t['id']}", "ts": t["buy_time"], "side": "buy", "price": t["buy_price"], "day": t["day"]})
            if t["status"] == "closed" and (t["sell_time"] or "") >= since:
                out.append({**base, "id": f"{m}:s{t['id']}", "ts": t["sell_time"], "side": "sell", "price": t["sell_price"], "pnl": t["pnl"],
                            "reason": REASONS.get(t["exit_reason"], t["exit_reason"] or ""), "day": t["day"]})
    out.sort(key=lambda x: datetime.fromisoformat(x["ts"]), reverse=True)
    return out[:limit]


# ============================================================================= simulaciones guardadas

def sims_file():
    return config.DATA_DIR / "sims.json"


def load_sims() -> list[dict]:
    try:
        x = json.loads(sims_file().read_text(encoding="utf-8"))
        return x if isinstance(x, list) else []
    except (OSError, ValueError):
        return []


def write_sims(rows: list[dict]) -> None:
    tmp = sims_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, sims_file())


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def clean_sim(body: dict) -> dict:
    """Lo que manda el panel, comprobado: textos cortos, números de verdad y un gráfico pequeño."""
    txt = lambda k, n: str(body.get(k) or "")[:n].strip()  # noqa: E731
    stats = body.get("stats") if isinstance(body.get("stats"), dict) else {}
    curve = []
    for p in body.get("curve") if isinstance(body.get("curve"), list) else []:
        try:
            d, v = datetime.fromisoformat(str(p[0])).date().isoformat(), _num(p[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if v is not None:
            curve.append([d, round(v, 3)])
    if len(curve) < 2 or _num(stats.get("pnl")) is None:
        raise HTTPException(400, "Esa simulación no tiene resultado que guardar.")
    curve = [list(x) for x in sorted({d: v for d, v in curve}.items())]
    if len(curve) > MAX_POINTS:  # menos puntos, pero siempre el primero y el último
        k = (len(curve) - 1) / (MAX_POINTS - 1)
        curve = [curve[round(i * k)] for i in range(MAX_POINTS)]
    rules = body.get("rules") if isinstance(body.get("rules"), dict) else None
    if rules and len(json.dumps(rules)) > 200_000:
        raise HTTPException(400, "Las reglas son demasiado grandes.")
    return {"id": uuid.uuid4().hex[:10], "name": txt("name", 60) or txt("bot", 40) or "Simulación", "at": datetime.now(config.ET).isoformat(),
            "mode": txt("mode", 40), "bot": txt("bot", 60), "und": txt("und", 20), "period": txt("period", 8), "costs": txt("costs", 20),
            "from": curve[0][0], "to": curve[-1][0], "capital": _num(body.get("capital")), "compound": bool(body.get("compound")),
            "verdict": txt("verdict", 40), "describe": txt("describe", 1500), "curve": curve, "rules": rules,
            "stats": {k: _num(stats.get(k)) for k in SIM_STATS}}


# ============================================================================= rutas

def register(app: FastAPI, st) -> None:
    from . import backup, remote

    @app.get("/api/v2/notices")
    def get_notices(limit: int = 200):
        return notices(st, datetime.now(config.ET), limit=max(1, min(limit, 500)))

    @app.get("/api/v2/sims")
    def sims():
        return [{k: v for k, v in x.items() if k != "rules"} for x in load_sims()]

    @app.post("/api/v2/sims")
    def save_sim(body: dict = Body(...)):
        new = clean_sim(body)
        with _lock:
            rows = load_sims()
            if len(rows) >= MAX_SIMS:
                raise HTTPException(409, f"Ya hay {MAX_SIMS} simulaciones guardadas: borra alguna antes.")
            write_sims([new, *rows])
        return {k: v for k, v in new.items() if k != "rules"}

    @app.get("/api/v2/sims/{sid}")
    def one_sim(sid: str):
        x = next((x for x in load_sims() if x.get("id") == sid), None)
        if not x:
            raise HTTPException(404, "Esa simulación ya no existe.")
        return x

    @app.post("/api/v2/sims/{sid}/delete")
    def delete_sim(sid: str):
        with _lock:
            rows = load_sims()
            left = [x for x in rows if x.get("id") != sid]
            if len(left) == len(rows):
                raise HTTPException(404, "Esa simulación ya no existe.")
            write_sims(left)
        return {"ok": True}

    @app.post("/api/v2/legal")
    def legal(body: dict = Body(...)):
        from .web_noise import LEGAL_VERSION
        if body.get("accept") is not True:
            raise HTTPException(400, "Hay que aceptarlo.")
        s = st("system")
        s.set_meta("legal", LEGAL_VERSION)
        s.set_meta("legal_at", datetime.now(config.ET).isoformat())
        return {"ok": True}

    @app.get("/api/v2/notify-lang")
    def notify_lang():
        return {"lang": config.NOTIFY_LANG}

    @app.post("/api/v2/notify-lang")
    def set_notify_lang(body: dict = Body(...)):
        if body.get("lang") not in ("es", "en"):
            raise HTTPException(400, "Idioma no válido.")
        config.save_env({"NOTIFY_LANG": body["lang"]})
        return {"lang": config.NOTIFY_LANG}

    @app.get("/api/v2/demo")
    def demo_status():
        from . import demo
        port = demo.running()
        return {"url": f"http://127.0.0.1:{port}" if port else None}

    @app.post("/api/v2/demo")
    def demo_start(request: Request):
        from . import demo
        if not remote.is_local(request.client.host if request.client else ""):
            raise HTTPException(403, "La demo solo se abre en el ordenador donde corre el programa.")
        port = demo.running()
        if not port:
            demo.launch()
        return {"url": f"http://127.0.0.1:{port}" if port else None}

    @app.get("/api/v2/backups")
    def backups():
        return {"list": backup.list_backups(), "supervised": os.environ.get("QQQBOTS_SUPERVISED") == "1"}

    @app.post("/api/v2/backups/restore")
    def restore(request: Request, body: dict = Body(...)):
        client = request.client.host if request.client else ""
        if not remote.is_local(client):
            raise HTTPException(403, "Las copias solo se restauran desde el ordenador donde corre el programa.")
        if os.environ.get("QQQBOTS_SUPERVISED") != "1":
            raise HTTPException(409, "El programa no funciona con supervisor: ciérralo y usa «qqq.cmd restore».")
        folder = str(body.get("folder") or "")
        try:
            backup.check(folder)
        except ValueError as e:
            raise HTTPException(400, f"No se puede restaurar: {e}.") from None
        health = json.loads(st("system").get_meta("health") or "null") or {}
        if health.get("is_open"):
            raise HTTPException(409, "El mercado está abierto: espera al cierre para restaurar una copia.")
        from .web_product import _modes
        for m in _modes(st):
            s = st(m)
            if s.open_trades() or any((v or {}).get("position") for v in s.statuses().values()):
                raise HTTPException(409, "Hay una operación abierta: ciérrala antes de restaurar una copia.")
        backup.request_restore(folder)
        threading.Timer(1.5, os._exit, [backup.RESTART_CODE]).start()  # el supervisor lo arranca y entonces se restaura
        return {"ok": True}
