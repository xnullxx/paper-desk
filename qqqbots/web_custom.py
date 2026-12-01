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
    POST /api/v2/custom/{id}/sensitivity  ¿aguanta si se retocan un poco sus números?
    GET  /api/v2/custom/{id}/export       el bot en un archivo .json para compartirlo
    POST /api/v2/import-bot            crear un bot (apagado) desde ese archivo
"""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import Body, FastAPI, HTTPException

from . import config
from . import custom_bots as CB
from . import custom_rules as CR
from . import noise_rules as R


EXPORT_FORMAT = "paper-desk-bot"
GALLERY = config.ROOT / "comunidad" / "bots"


def check_capital(v) -> float:
    from .web import check_capital as f
    return f(v)


def gallery() -> list[dict]:
    """Bots compartidos en comunidad/bots/*.paperdesk.json (los que no se puedan leer se saltan)."""
    import json as _json
    out = []
    for f in sorted(GALLERY.glob("*.paperdesk.json")) if GALLERY.exists() else []:
        try:
            d = _json.loads(f.read_text(encoding="utf-8"))
            if d.get("format") != EXPORT_FORMAT or not isinstance(d.get("rules"), dict):
                continue
            r = CR.validate(d["rules"])
            out.append({"file": f.name, "name": str(d.get("name") or f.stem)[:40], "author": str(d.get("author") or "")[:60],
                        "notes": str(d.get("notes") or "")[:600], "und": r["und"], "color": d.get("color"),
                        "describe": CR.describe(r), "doc": d})
        except Exception:  # noqa: BLE001
            continue
    return out


def _plugins() -> list:
    from . import plugins
    try:
        return plugins.catalog()
    except Exception:  # noqa: BLE001
        return []


def clean_rules(rules) -> dict:
    """CR.validate, pero un texto o un JSON con otra forma da un 400 claro en vez de un error interno."""
    if not isinstance(rules, dict):
        raise HTTPException(400, "Las reglas no tienen el formato correcto.")
    try:
        return CR.validate(rules)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Las reglas no tienen el formato correcto.") from None


def _events_summary() -> dict:
    from . import events
    try:
        return events.summary()
    except Exception:  # noqa: BLE001
        return {"earnings": {}, "cpi": 0, "nfp": 0, "updated": {}}


def _catalog() -> dict:
    from .costs import MODELS
    from .market import fomc_days
    from .web_noise import pair_label
    fomc = sorted(fomc_days())
    return {
        "underlyings": {k: {"label": v["label"], "group": v.get("group", ""),
                            "pairs": [{"value": lev, "label": pair_label(lev, b, s), "short": bool(s)}
                                      for lev, (b, s) in sorted(v["pairs"].items(), reverse=True)]}
                        for k, v in CR.UNDERLYINGS.items()},
        "operands": CR.OPERANDS, "ops": CR.OPS, "groups": CR.GROUPS, "check_times": R.CHECK_TIMES,
        "templates": {k: {"label": v["label"], "help": v["help"]} for k, v in CR.TEMPLATES.items()},
        "every": [1, 2, 5, 10, 15, 30, 60], "timeframes": list(CR.TIMEFRAMES), "palette": CB.PALETTE,
        "costs": MODELS, "fomc": {"from": fomc[0].isoformat(), "to": fomc[-1].isoformat(), "n": len(fomc)},
        "events": _events_summary(),
        "plugins": _plugins(),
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
        closed = [t for t in trades if t["status"] == "closed" and (t["kind"] == "virtual") == ds.signals_only]
        realized = round(sum(t["pnl"] or 0 for t in closed), 2)
        pos = (s.statuses().get(b["name"], {}) or {}).get("position")
        return {**b, "rules": r, "describe": CR.describe(r), "problems": CR.problems(r), "issues": CR.issues(r),
                "capital": ds.capital, "compound": ds.compound, "paused": ds.paused, "signals_only": ds.signals_only,
                "capital_now": round(ds.capital + realized, 2) if ds.compound else ds.capital,
                "realized_total": realized, "n_trades": len(closed), "open_position": bool(pos),
                "validation_fresh": bool(b.get("validation") and b["validation"].get("rules") == r)}

    @app.get("/api/v2/builder/catalog")
    def catalog():
        return _catalog()

    @app.post("/api/v2/builder/check")
    def check(body: dict = Body(...)):
        """Avisos de unas reglas sin guardarlas (mientras se editan)."""
        raw = body.get("rules")
        r = clean_rules(raw)
        a, b = str(raw.get("entry_start") or ""), str(raw.get("entry_end") or "")
        if len(a) == len(b) == 5 and a >= b:  # al guardar se vuelve al horario por defecto: mejor decirlo antes
            r = {**r, "entry_start": a, "entry_end": b}
        return {"issues": CR.issues(r)}

    @app.get("/api/v2/gallery")
    def gallery_list():
        return [{k: v for k, v in g.items() if k != "doc"} for g in gallery()]

    @app.post("/api/v2/gallery/import")
    def gallery_import(body: dict = Body(...)):
        g = next((x for x in gallery() if x["file"] == body.get("file")), None)
        if not g:
            raise HTTPException(404, "Ese bot no está en la galería.")
        return import_bot({"bot": g["doc"]})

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
        cap = check_capital(body["capital"]) if "capital" in body else None  # antes de guardar nada
        if "name" in body:
            name = str(body["name"]).strip()[:40]
            if name:
                patch["name"] = name
        if body.get("color") in CB.PALETTE:
            patch["color"] = body["color"]
        if "rules" in body:
            new = clean_rules(body["rules"])
            if b.get("open_position") or (st(bot_id).statuses().get(b["name"], {}) or {}).get("position"):
                if new["und"] != CR.validate(b["rules"])["und"] or new["leverage"] != CR.validate(b["rules"])["leverage"]:
                    raise HTTPException(409, "No se puede cambiar el índice ni el ETF con una operación abierta.")
            patch["rules"] = new
            from . import versions
            was = CR.validate(b["rules"])
            if was != new:
                versions.add(st(bot_id), was, new, CR.describe(new), CR.describe(was), str(body.get("version_note") or "")[:120])
        s = st(bot_id)
        if patch.get("name", b["name"]) != b["name"]:
            if (s.statuses().get(b["name"], {}) or {}).get("position") or s.open_trades():
                raise HTTPException(409, "Tiene una operación abierta: espera a que se cierre para cambiarle el nombre.")
            s.rename_bot(b["name"], patch["name"])
        if patch:
            b = CB.update(bot_id, **patch)
        desk = {}
        if "capital" in body:
            desk["capital"] = cap
        if "compound" in body:
            desk["compound"] = bool(body["compound"])
        if "signals_only" in body and bool(body["signals_only"]) != s.get_desk().signals_only:
            if (s.statuses().get(b["name"], {}) or {}).get("position") or s.open_trades():
                raise HTTPException(409, "Tiene una operación abierta: espera a que se cierre para cambiar el modo.")
            desk["signals_only"] = bool(body["signals_only"])
        if desk:
            s.update_desk(desk)
        s.event("desk", "cmd", f"bot guardado desde el panel ({', '.join(list(patch) + list(desk)) or 'sin cambios'})")
        return _payload(b)

    def _lab(rules: dict):
        from .web_noise import _sim_data
        spec = {"und": rules["und"], "pairs": CR.UNDERLYINGS[rules["und"]]["pairs"]}
        q, etf, bull, bear = _sim_data(spec, rules["leverage"])
        return q, etf, bull, bear, CR.daily_data(rules)

    @app.post("/api/v2/custom/{bot_id}/simulate")
    def simulate(bot_id: str, body: dict = Body(...)):
        from . import lab
        from .costs import Costs
        b = _bot(bot_id)
        rules = clean_rules(body.get("rules") or b["rules"])
        if rules.get("source") == "webhook":
            raise HTTPException(400, "Este bot recibe sus decisiones de TradingView: simula la estrategia en TradingView.")
        model = lab.costs_model(body)
        costs = Costs(model)
        ds = st(bot_id).get_desk()
        capital = check_capital(body["capital"]) if body.get("capital") is not None else float(ds.capital)
        compound = bool(body.get("compound", ds.compound))
        q, etf, bull, bear, dd = _lab(rules)
        start, end = lab.period_dates(sorted(q), body.get("period"), "1y")
        res = CR.simulate(q, etf, rules, start, end, capital=capital, compound=compound, costs=costs, daily=dd)
        val = CR.validation(q, etf, rules, costs=costs, daily=dd)
        if rules == CR.validate(b["rules"]):  # resultado de las reglas guardadas: se recuerda para avisar al activar
            CB.update(bot_id, validation={**{k: v for k, v in val.items() if k != "windows"}, "rules": rules,
                                          "costs": model, "at": datetime.now(config.ET).isoformat()})
        return {"period": body.get("period", "1y"), "capital": capital, "compound": compound, "costs": model,
                "result": lab.report(res, capital, compound, start, end, rules["und"], f"{bull} / {bear or '—'}", q,
                                     st(bot_id), {"rules": rules, "costs": model}),
                "validation": val, "saved_rules": rules == CR.validate(b["rules"])}

    @app.post("/api/v2/custom/{bot_id}/replay")
    def replay(bot_id: str, body: dict = Body(...)):
        """Un día simulado con todo el detalle: velas, líneas de los indicadores, decisiones y operaciones."""
        from datetime import date as _date

        from . import lab
        from .costs import Costs
        b = _bot(bot_id)
        rules = clean_rules(body.get("rules") or b["rules"])
        q, etf, bull, bear, dd = _lab(rules)
        try:
            day = _date.fromisoformat(str(body.get("day")))
        except ValueError:
            raise HTTPException(400, "Fecha no válida.") from None
        if day not in q:
            raise HTTPException(404, "No hay datos de ese día (fin de semana, festivo o fuera de la historia).")
        tr: dict = {}
        res = CR.simulate(q, etf, rules, day, day, capital=float(st(bot_id).get_desk().capital), compound=False,
                          costs=Costs(lab.costs_model(body)), daily=dd, trace=tr)
        if not tr:
            raise HTTPException(400, "Ese día no se pudo simular (faltan días de historia antes).")
        return lab.day_view(q, res, tr, day, lab.ctx_lines(tr["ctx"], rules, day))

    @app.post("/api/v2/custom/{bot_id}/sensitivity")
    def sensitivity(bot_id: str, body: dict = Body(...)):
        from . import lab
        from .costs import Costs
        b = _bot(bot_id)
        rules = clean_rules(body.get("rules") or b["rules"])
        costs = Costs(lab.costs_model(body))
        q, etf, bull, bear, dd = _lab(rules)
        start, end = lab.period_dates(sorted(q), body.get("period"), "3y")
        capital = float(st(bot_id).get_desk().capital)

        def run(v):
            return CR.simulate(q, etf, v or rules, start, end, capital=capital, compound=False, costs=costs, daily=dd)

        out = lab.sensitivity(run, CR.variants(rules), capital)
        return {**out, "from": start.isoformat(), "to": end.isoformat(), "period": body.get("period", "3y")}

    @app.get("/api/v2/custom/{bot_id}/export")
    def export(bot_id: str):
        import json as _json

        from fastapi.responses import Response
        b = _bot(bot_id)
        doc = {"format": EXPORT_FORMAT, "version": 1, "name": b["name"], "color": b["color"],
               "template": b.get("template", "blank"), "rules": CR.validate(b["rules"]),
               "describe": CR.describe(CR.validate(b["rules"])), "exported": datetime.now(config.ET).isoformat()}
        safe = "".join(ch if ch.isalnum() else "_" for ch in b["name"]).strip("_") or "bot"
        return Response(_json.dumps(doc, ensure_ascii=False, indent=1), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="{safe}.paperdesk.json"'})

    @app.post("/api/v2/import-bot")
    def import_bot(body: dict = Body(...)):
        doc = body.get("bot") if isinstance(body.get("bot"), dict) else body
        if doc.get("format") != EXPORT_FORMAT or not isinstance(doc.get("rules"), dict):
            raise HTTPException(400, "Ese archivo no es un bot exportado desde Paper Desk.")
        n = CB.create(str(doc.get("name") or "Bot importado")[:40], str(doc.get("template") or "blank")[:20],
                      rules=CR.validate(doc["rules"]))
        if doc.get("color") in CB.PALETTE:
            n = CB.update(n["id"], color=doc["color"])
        st(n["id"]).event("desk", "cmd", "bot importado desde un archivo")
        return _payload(n)

    @app.post("/api/v2/custom/{bot_id}/activate")
    def activate(bot_id: str, body: dict = Body(...)):
        b = _bot(bot_id)
        on = bool(body.get("active"))
        src = b["rules"].get("source", "rules")
        if on and src == "rules" and not any(b["rules"][g]["enabled"] and b["rules"][g]["conds"] for g in ("long", "short")):
            raise HTTPException(400, "Este bot no tiene reglas para abrir operaciones.")
        if on and src == "python":
            from . import plugins
            m = plugins.load((b["rules"].get("plugin") or {}).get("name", ""))
            if isinstance(m, str):
                raise HTTPException(400, f"No se puede activar: {m}.")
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
