"""API del constructor de bots (panel → "Crear bots").

    GET  /api/v2/builder/catalog          índices, ETFs, indicadores, comparaciones, plantillas (textos en español)
    GET  /api/v2/custom                   lista de bots creados (sin los eliminados)
    POST /api/v2/custom                   crear {name, template, und}
    GET  /api/v2/custom/{id}              reglas, resumen en texto, avisos, capital
    POST /api/v2/custom/{id}              guardar {name?, color?, rules?, capital?, compound?}
    POST /api/v2/custom/{id}/simulate     simular {rules?, period} (sin guardar) + comprobación "pasa / no pasa"
    POST /api/v2/custom/{id}/activate     {active: true|false}
    POST /api/v2/custom/{id}/duplicate
    POST /api/v2/custom/{id}/delete       solo sin operación abierta (se archiva: su historial se conserva)
"""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import Body, FastAPI, HTTPException

from . import config
from . import custom_bots as CB
from . import custom_rules as CR
from . import noise_rules as R


def _catalog() -> dict:
    return {
        "underlyings": {k: {"label": v["label"], "pairs": [{"value": lev, "label": f"{lev}x · {b} / {s}"}
                                                           for lev, (b, s) in sorted(v["pairs"].items(), reverse=True)]}
                        for k, v in CR.UNDERLYINGS.items()},
        "operands": CR.OPERANDS, "ops": CR.OPS, "groups": CR.GROUPS, "check_times": R.CHECK_TIMES,
        "templates": {k: {"label": v["label"], "help": v["help"]} for k, v in CR.TEMPLATES.items()},
        "every": [1, 2, 5, 10, 15, 30, 60], "palette": CB.PALETTE,
    }


def register(app: FastAPI, st) -> None:
    def _bot(bot_id: str) -> dict:
        b = CB.get(bot_id)
        if not b or b.get("archived"):
            raise HTTPException(404, "Ese bot no existe")
        return b

    def _payload(b: dict) -> dict:
        s = st(b["id"])
        ds = s.get_desk()
        r = CR.validate(b["rules"])
        trades = [t for t in s.trades() if t["bot"] == b["name"]]
        closed = [t for t in trades if t["status"] == "closed"]
        realized = round(sum(t["pnl"] or 0 for t in closed), 2)
        pos = (s.statuses().get(b["name"], {}) or {}).get("position")
        return {**b, "rules": r, "describe": CR.describe(r), "problems": CR.problems(r),
                "capital": ds.capital, "compound": ds.compound, "paused": ds.paused,
                "capital_now": round(ds.capital + realized, 2) if ds.compound else ds.capital,
                "realized_total": realized, "n_trades": len(closed), "open_position": bool(pos),
                "validation_fresh": bool(b.get("validation") and b["validation"].get("rules") == r)}

    @app.get("/api/v2/builder/catalog")
    def catalog():
        return _catalog()

    @app.get("/api/v2/custom")
    def list_bots():
        return [_payload(b) for b in CB.load_all()]

    @app.post("/api/v2/custom")
    def create(body: dict = Body(...)):
        b = CB.create(body.get("name", ""), body.get("template", "blank"), body.get("und", "QQQ"))
        st(b["id"]).event("desk", "cmd", f"bot creado desde la plantilla '{b['template']}'")
        return _payload(b)

    @app.get("/api/v2/custom/{bot_id}")
    def get_bot(bot_id: str):
        return _payload(_bot(bot_id))

    @app.post("/api/v2/custom/{bot_id}")
    def save(bot_id: str, body: dict = Body(...)):
        b = _bot(bot_id)
        patch = {}
        if "name" in body:
            name = str(body["name"]).strip()[:40]
            if name:
                patch["name"] = name
        if body.get("color") in CB.PALETTE:
            patch["color"] = body["color"]
        if "rules" in body:
            new = CR.validate(body["rules"])
            if b.get("open_position") or (st(bot_id).statuses().get(b["name"], {}) or {}).get("position"):
                if new["und"] != CR.validate(b["rules"])["und"] or new["leverage"] != CR.validate(b["rules"])["leverage"]:
                    raise HTTPException(409, "No se puede cambiar el índice ni el ETF con una operación abierta.")
            patch["rules"] = new
        if patch:
            b = CB.update(bot_id, **patch)
        s = st(bot_id)
        desk = {}
        if "capital" in body:
            desk["capital"] = float(body["capital"])
        if "compound" in body:
            desk["compound"] = bool(body["compound"])
        if desk:
            s.update_desk(desk)
        s.event("desk", "cmd", f"bot guardado desde el panel ({', '.join(list(patch) + list(desk)) or 'sin cambios'})")
        return _payload(b)

    @app.post("/api/v2/custom/{bot_id}/simulate")
    def simulate(bot_id: str, body: dict = Body(...)):
        from .web_noise import _sim_data, _sim_summary
        b = _bot(bot_id)
        rules = CR.validate(body.get("rules") or b["rules"])
        spec = {"und": rules["und"], "pairs": CR.UNDERLYINGS[rules["und"]]["pairs"]}
        months = {"1m": 1, "3m": 3, "6m": 6, "1y": 12, "3y": 36, "10y": 120}.get(body.get("period", "1y"), 12)
        ds = st(bot_id).get_desk()
        capital = float(body.get("capital") or ds.capital)
        compound = bool(body.get("compound", ds.compound))
        q, etf, bull, bear = _sim_data(spec, rules["leverage"])
        days = sorted(q)
        end = days[-1]
        start = max(days[0], end - timedelta(days=round(months * 30.44)))
        res = CR.simulate(q, etf, rules, start, end, capital=capital, compound=compound)
        val = CR.validation(q, etf, rules)
        if rules == CR.validate(b["rules"]):  # resultado de las reglas guardadas: se recuerda para avisar al activar
            CB.update(bot_id, validation={**val, "rules": rules, "at": datetime.now(config.ET).isoformat()})
        return {"period": body.get("period", "1y"), "capital": capital, "compound": compound,
                "result": {**_sim_summary(res, capital, compound), "from": start.isoformat(), "to": end.isoformat(),
                           "etfs": f"{bull} / {bear}"},
                "validation": val, "saved_rules": rules == CR.validate(b["rules"])}

    @app.post("/api/v2/custom/{bot_id}/activate")
    def activate(bot_id: str, body: dict = Body(...)):
        b = _bot(bot_id)
        on = bool(body.get("active"))
        if on and not any(b["rules"][g]["enabled"] and b["rules"][g]["conds"] for g in ("long", "short")):
            raise HTTPException(400, "Este bot no tiene reglas para abrir operaciones.")
        b = CB.update(bot_id, active=on, activated_at=datetime.now(config.ET).isoformat() if on else b.get("activated_at"))
        s = st(bot_id)
        if on:
            s.update_desk({"paused": False})
        s.event("desk", "cmd", "activado en paper" if on else "desactivado")
        return _payload(b)

    @app.post("/api/v2/custom/{bot_id}/duplicate")
    def duplicate(bot_id: str):
        b = _bot(bot_id)
        n = CB.create(f"{b['name']} (copia)"[:40], b.get("template", "blank"), rules=b["rules"])
        return _payload(n)

    @app.post("/api/v2/custom/{bot_id}/delete")
    def delete(bot_id: str):
        b = _bot(bot_id)
        s = st(bot_id)
        if (s.statuses().get(b["name"], {}) or {}).get("position") or [t for t in s.open_trades() if t["bot"] == b["name"]]:
            raise HTTPException(409, "Tiene una operación abierta: ciérrala antes de eliminar el bot.")
        CB.update(bot_id, archived=True, active=False)
        s.event("desk", "cmd", "eliminado desde el panel (historial conservado)")
        return {"ok": True}
