"""API del panel nuevo (bots de zona de ruido): resumen de los bots y detalle de cada uno.

    GET /api/v2/overview          estado del mercado y del programa + resumen de cada bot
    GET /api/v2/bot/{mode}?day=   detalle de un bot: velas del índice, zonas, decisiones, operaciones, capital
Las acciones (pausar, cerrar, capital, reinvertir) usan /api/control y /api/desk con ?mode=<modo del bot>.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import Body, FastAPI, HTTPException

from . import config
from . import noise_rules as R
from .noise_live import SPECS, default_cfg, describe

NOISE_MODES = tuple(SPECS)


def pair_label(lev: int, b: str, s: str | None) -> str:
    return f"{lev}x · {b} / {s}" if s else f"{lev}x · {b} (solo compras)"


def pair_options(spec: dict) -> list[dict]:
    return [{"value": lev, "label": pair_label(lev, b, s)} for lev, (b, s) in sorted(spec["pairs"].items(), reverse=True)]


def config_payload(s, mode: str) -> dict:
    spec = SPECS[mode]
    dflt = default_cfg(spec)
    cfg = R.load(s, spec["config"])
    schema = json.loads(json.dumps(R.SCHEMA))
    for g in schema:
        for f in g["fields"]:
            if f.get("options") == "pairs":
                f["options"] = pair_options(spec)
    return {"mode": mode, "name": spec["name"], "config": cfg.to_dict(), "defaults": dflt.to_dict(), "schema": schema,
            "check_times": R.CHECK_TIMES, "describe": describe(spec, cfg), "describe_default": describe(spec, dflt),
            "changed": [k for k, v in cfg.to_dict().items() if v != dflt.to_dict()[k]]}


_DATA: dict = {}


def _sim_data(spec: dict, lev: int):
    """Velas de 1 min (caché en disco de noise.load) del índice y del par de ETFs; se guardan en memoria 1 hora."""
    import time as _t

    from . import noise
    bull, bear = spec["pairs"][lev]
    key = (spec["und"], bull, bear)
    hit = _DATA.get(key)
    if hit and _t.time() - hit[0] < 3600:
        return hit[1]
    end = datetime.now(config.ET).date()
    q = noise.load(spec["und"], date(2016, 9, 1), end)
    noise.session_lengths(q)
    etf = {x: noise.load(x, date(2017, 1, 1), end) for x in (bull, bear) if x}
    _DATA[key] = (_t.time(), (q, etf, bull, bear))
    return _DATA[key][1]


def _sim_summary(res: dict, start_capital: float, compound: bool) -> dict:
    tr = res["trades"]
    pnls = [t["pnl"] for t in tr]
    gp, gl = sum(p for p in pnls if p > 0), -sum(p for p in pnls if p < 0)
    eq = start_capital
    peak, dd = eq, 0.0
    for e in res["equity"]:
        eq = e["capital"] if compound else start_capital + (e["capital"] - start_capital)
        peak = max(peak, eq)
        dd = min(dd, eq / peak - 1)
    months = defaultdict(float)
    for t in tr:
        months[t["day"][:7]] += t["pnl"]
    reasons = defaultdict(lambda: [0, 0.0])
    for t in tr:
        reasons[t["reason"]][0] += 1
        reasons[t["reason"]][1] += t["pnl"]
    final = start_capital + res["realized"]
    return {"pnl": round(res["realized"], 2), "final": round(final, 2), "pct": round(res["realized"] / start_capital, 4),
            "n": len(tr), "win_rate": round(sum(p > 0 for p in pnls) / len(pnls), 3) if pnls else None,
            "pf": round(gp / gl, 2) if gl else None, "max_dd_pct": round(dd, 4),
            "months_pos": sum(v > 0 for v in months.values()), "months": len(months),
            "monthly": [{"month": k, "pnl": round(v, 2)} for k, v in sorted(months.items())],
            "equity": [{"day": e["day"], "capital": e["capital"]} for e in res["equity"]],
            "reasons": {k: {"n": v[0], "pnl": round(v[1], 2)} for k, v in reasons.items()}}


def _chart_time(t: datetime) -> int:
    import calendar
    return calendar.timegm(t.replace(tzinfo=None).timetuple())


def _trade_view(t: dict) -> dict:
    keys = ("id", "bot", "side", "contract", "qty", "buy_time", "buy_price", "sell_time", "sell_price", "held_s",
            "exit_reason", "pnl", "pnl_pct", "und_buy", "und_sell", "status", "day", "signal", "spread_buy", "slip_buy")
    return {k: t.get(k) for k in keys}


def _stats(closed: list[dict], start_capital: float) -> dict:
    pnls = [t["pnl"] or 0 for t in closed]
    gp, gl = sum(p for p in pnls if p > 0), -sum(p for p in pnls if p < 0)
    by_day = defaultdict(float)
    for t in closed:
        by_day[t["day"]] += t["pnl"] or 0
    eq = peak = start_capital
    dd = 0.0
    for d in sorted(by_day):
        eq += by_day[d]
        peak = max(peak, eq)
        dd = min(dd, eq / peak - 1 if peak else 0)
    return {"n": len(pnls), "wins": sum(p > 0 for p in pnls), "losses": sum(p <= 0 for p in pnls),
            "win_rate": round(sum(p > 0 for p in pnls) / len(pnls), 3) if pnls else None,
            "pf": round(gp / gl, 2) if gl else None, "best": max(pnls) if pnls else None,
            "worst": min(pnls) if pnls else None, "avg": round(sum(pnls) / len(pnls), 2) if pnls else None,
            "max_dd_pct": round(dd, 4), "green_days": sum(v > 0 for v in by_day.values()), "days": len(by_day)}


def bot_meta(s, mode: str) -> dict:
    """Lo que cambia entre un bot NOISE y uno creado: ETFs, reglas en texto y la "configuración" que usa el panel."""
    if mode in SPECS:
        spec = SPECS[mode]
        cfg = R.load(s, spec["config"])
        bull, bear = spec["pairs"].get(cfg.leverage, (spec["bull"], spec["bear"]))
        return {"spec": spec, "kind": "noise", "bull": bull, "bear": bear, "rules": describe(spec, cfg),
                "cfg": cfg.to_dict(), "cfg_changed": cfg.to_dict() != default_cfg(spec).to_dict()}
    from . import custom_bots as CB
    from . import custom_rules as CR
    bot = CB.get(mode)
    if not bot:
        raise HTTPException(404)
    spec, r = CB.spec_for(bot), CR.validate(bot["rules"])
    ev = r["eval"]
    cfg = {"checks": ev["times"] if ev["mode"] == "times" else [], "every_min": ev["every_min"] if ev["mode"] == "every" else None,
           "close_before_min": r["protect"]["close_before_min"], "stop_loss": r["protect"]["stop_loss"],
           "take_profit": r["protect"]["take_profit"], "trailing": r["protect"]["trailing"],
           "allow_long": r["long"]["enabled"] and bool(r["long"]["conds"]),
           "allow_short": r["short"]["enabled"] and bool(r["short"]["conds"]),
           "entry_start": r["entry_start"], "entry_end": r["entry_end"]}
    return {"spec": spec, "kind": "custom", "bull": spec["bull"], "bear": spec["bear"], "rules": CR.describe(r),
            "cfg": cfg, "cfg_changed": False, "bot": bot}


def bot_summary(s, mode: str, now: datetime) -> dict:
    meta = bot_meta(s, mode)
    spec = meta["spec"]
    name = spec["name"]
    ds = s.get_desk()
    trades = [t for t in s.trades() if t["bot"] == name]
    closed = [t for t in trades if t["status"] == "closed"]
    closed = [t for t in closed if (t["kind"] == "virtual") == ds.signals_only]  # dinero o virtual, nunca mezclados
    realized = round(sum(t["pnl"] or 0 for t in closed), 2)
    st = s.statuses().get(name, {})
    today = now.date().isoformat()
    today_closed = sum(t["pnl"] or 0 for t in closed if t["day"] == today)
    pos = st.get("position")
    unreal = (pos or {}).get("unreal") or 0.0
    capital_now = round(ds.capital + realized, 2) if ds.compound else float(ds.capital)
    decisions = [r for r in s.signal_log(today, today) if r["bot"] == name]
    return {
        "mode": mode, "name": name, "tab": spec.get("tab") or spec["und"], "und": spec["und"], "bull": meta["bull"], "bear": meta["bear"], "kind": meta["kind"],
        "color": spec["color"], "rules": meta["rules"], "cfg": meta["cfg"], "cfg_changed": meta["cfg_changed"],
        "day_note": st.get("day_note"), "sides": st.get("sides"),
        "settings": {"paused": ds.paused, "compound": ds.compound, "capital": ds.capital,
                     "signals_only": ds.signals_only, "max_loss_day": ds.max_loss_day, "max_loss_week": ds.max_loss_week,
                     "max_loss_month": ds.max_loss_month},
        "capital_start": ds.capital, "capital_now": capital_now, "capital_today": st.get("capital") or capital_now,
        "realized_total": realized, "today_realized": round(today_closed, 2), "unrealized": round(unreal, 2),
        "position": pos, "zone": st.get("zone"), "zones": st.get("zones") or [], "und_price": st.get("und_price"),
        "status_day": st.get("day"), "status_updated": st.get("updated"), "decisions": decisions,
        "trades_today": [_trade_view(t) for t in trades if t["day"] == today],
        "recent": [_trade_view(t) for t in sorted(trades, key=lambda t: t["buy_time"] or "", reverse=True)[:6]],
        "stats": _stats(closed, ds.capital),
    }


OVERLAY_COLORS = ["#facc15", "#a78bfa", "#34d399", "#fb923c", "#e879f9", "#60a5fa"]


def _overlays(s, meta: dict, d: date) -> list[dict]:
    """Líneas del gráfico para los indicadores de precio que usan las reglas de un bot creado (EMA, VWAP, rangos…)."""
    from . import custom_rules as CR
    r = CR.validate(meta["bot"]["rules"])
    want, seen = [], set()
    for _, c in CR.rule_conds(r):
        for o in (c["left"], c["right"]):
            key = json.dumps(o, sort_keys=True)
            if (CR.unit_of(o) == "price" and o["kind"] not in ("price", "zone_high", "zone_low") and not o.get("ago")
                    and key not in seen):
                seen.add(key)
                want.append(o)
    if not want:
        return []
    days = [x for x in s.days() if x < d.isoformat()]
    prev = s.bars(days[-1], days[-1]) if days else []
    today = s.bars(d.isoformat(), d.isoformat())
    by_k = {(b.t.hour - 9) * 60 + b.t.minute - 30: b for b in today}
    if not by_k:
        return []
    c, h, l, v, last, times = [], [], [], [], None, []
    for k in range(max(by_k) + 1):
        b = by_k.get(k)
        x = b.c if b else (last if last is not None else today[0].o)
        c.append(x), h.append(b.h if b else x), l.append(b.l if b else x), v.append(b.v if b else 0.0)
        last = x
        times.append(_chart_time(datetime.combine(d, datetime.min.time()).replace(hour=9, minute=30) + timedelta(minutes=k)))
    ctx = CR.DayCtx(d, c, h, l, v, [b.c for b in prev][-400:], today[0].o, prev[-1].c if prev else today[0].o, [])
    out, bar_times = [], {_chart_time(b.t) for b in today}
    for i, o in enumerate(want[:6]):
        ser = ctx.series(o)
        pts = [{"time": t, "value": round(x, 4)} for t, x in zip(times, ser) if x is not None and t in bar_times]
        out.append({"label": CR.operand_text(o), "color": OVERLAY_COLORS[i % len(OVERLAY_COLORS)], "points": pts})
    return out


LEGAL_VERSION = "2026-12"  # si cambia el aviso legal, se vuelve a pedir


def _setup_status() -> dict:
    from .connections import status
    return status()


def register(app: FastAPI, st) -> None:
    """Añade las rutas /api/v2 a la app; `st(mode)` devuelve la base de cada modo."""

    @app.get("/api/v2/overview")
    def overview():
        now = datetime.now(config.ET)
        health = json.loads(st("system").get_meta("health") or "null") or {}
        from . import custom_bots as CB
        modes = list(NOISE_MODES)
        for b in CB.load_all():  # los bots creados activados (o con una operación abierta) salen junto a los NOISE
            if b.get("active") or (st(b["id"]).statuses().get(b["name"], {}) or {}).get("position"):
                modes.append(b["id"])
        bots = [bot_summary(st(m), m, now) for m in modes]
        alerts = [{**e, "mode": None} for e in st("system").events(20, kind="alert")]
        for m in modes:
            alerts += [{**e, "mode": m} for e in st(m).events(20, kind="alert")]
        alerts.sort(key=lambda e: e["ts"], reverse=True)
        return {
            "now": now.isoformat(), "market": {k: health.get(k) for k in (
                "is_open", "next_open", "next_close", "state", "state_text", "last_bar", "alpaca", "telegram",
                "telegram_error", "updated", "errors", "last_error")},
            "bots": bots, "alerts": alerts[:6], "setup": _setup_status(), "demo": config.DEMO, "legal": st("system").get_meta("legal") == LEGAL_VERSION,
            "totals": {"capital_now": round(sum(b["capital_now"] for b in bots), 2),
                       "capital_start": round(sum(b["capital_start"] for b in bots), 2),
                       "realized_total": round(sum(b["realized_total"] for b in bots), 2),
                       "today": round(sum(b["today_realized"] + b["unrealized"] for b in bots), 2)},
        }

    @app.get("/api/v2/bot/{mode}")
    def bot_detail(mode: str, day: str | None = None):
        s = st(mode)
        meta = bot_meta(s, mode)
        spec = meta["spec"]
        name = spec["name"]
        now = datetime.now(config.ET)
        days = s.days()
        d = date.fromisoformat(day) if day else (date.fromisoformat(days[-1]) if days else now.date())
        di = d.isoformat()
        bars = [{"time": _chart_time(b.t), "open": b.o, "high": b.h, "low": b.l, "close": b.c}
                for b in s.bars(di, di)]
        zmeta = json.loads(s.get_meta(f"zones_{di}") or "null")
        trades = [t for t in s.trades() if t["bot"] == name]
        closed = [t for t in trades if t["status"] == "closed"]
        ds = s.get_desk()
        by_day = defaultdict(float)
        for t in closed:
            by_day[t["day"]] += t["pnl"] or 0
        eq, equity = float(ds.capital), []
        for dd in sorted(by_day):
            eq += by_day[dd]
            equity.append({"day": dd, "capital": round(eq, 2), "pnl": round(by_day[dd], 2)})
        months = defaultdict(lambda: {"pnl": 0.0, "n": 0, "wins": 0})
        for t in closed:
            m = months[t["day"][:7]]
            m["pnl"] += t["pnl"] or 0
            m["n"] += 1
            m["wins"] += (t["pnl"] or 0) > 0
        overlays = _overlays(s, meta, d) if meta["kind"] == "custom" and bars else []
        return {
            "mode": mode, "name": name, "tab": spec.get("tab") or spec["und"], "und": spec["und"], "bull": meta["bull"], "bear": meta["bear"], "cfg": meta["cfg"],
            "kind": meta["kind"], "rules": meta["rules"], "overlays": overlays,
            "color": spec["color"], "day": di, "days": days, "bars": bars, "note": (zmeta or {}).get("note"),
            "zones": (zmeta or {}).get("zones", []), "open": (zmeta or {}).get("open"),
            "prev_close": (zmeta or {}).get("prev_close"),
            "decisions": [r for r in s.signal_log(di, di) if r["bot"] == name],
            "trades_day": [_trade_view(t) for t in trades if t["day"] == di],
            "trades": [_trade_view(t) for t in sorted(trades, key=lambda t: t["buy_time"] or "", reverse=True)[:500]],
            "equity": equity, "capital_start": ds.capital,
            "monthly": [{"month": k, "pnl": round(v["pnl"], 2), "n": v["n"], "wins": v["wins"]}
                        for k, v in sorted(months.items())],
            "stats": _stats(closed, ds.capital),
        }

    # ------------------------------------------------------------------ configuración de la estrategia de cada bot
    def _mode(mode: str):
        if mode not in NOISE_MODES:
            raise HTTPException(404)
        return st(mode)

    @app.get("/api/v2/config/{mode}")
    def get_config(mode: str):
        return config_payload(_mode(mode), mode)

    @app.post("/api/v2/config/{mode}")
    def set_config(mode: str, body: dict = Body(...)):
        s = _mode(mode)
        old = R.load(s, SPECS[mode]["config"]).to_dict()
        new = R.validate({**old, **(body.get("config") or {})}, SPECS[mode]["pairs"])
        R.save(s, new)
        from . import versions
        if old != new.to_dict():
            spec = SPECS[mode]
            versions.add(s, old, new.to_dict(), describe(spec, new), describe(spec, R.validate(old, spec["pairs"])), str(body.get("version_note") or "")[:120])
        diff = {k: v for k, v in new.to_dict().items() if old.get(k) != v}
        s.event("desk", "cmd", f"estrategia cambiada desde el panel: {diff}" if diff else "estrategia guardada sin cambios")
        return config_payload(s, mode)

    @app.post("/api/v2/config/{mode}/reset")
    def reset_config(mode: str):
        s = _mode(mode)
        from . import versions
        was, new = R.load(s, SPECS[mode]["config"]), default_cfg(SPECS[mode])
        R.save(s, new)
        if was.to_dict() != new.to_dict():
            versions.add(s, was.to_dict(), new.to_dict(), describe(SPECS[mode], new), describe(SPECS[mode], was), "Valores por defecto")
        s.event("desk", "cmd", "estrategia restablecida a los valores por defecto")
        return config_payload(s, mode)

    @app.post("/api/v2/simulate/{mode}")
    def simulate(mode: str, body: dict = Body(...)):
        """Simula la configuración recibida (sin guardarla) y la de por defecto en el mismo periodo, con métricas,
        comparación con comprar y mantener el índice y la comprobación en el tiempo (toda la historia, capital fijo)."""
        from . import lab
        from .costs import Costs
        from .custom_rules import split_check
        from .metrics import window_verdict, windows
        s = _mode(mode)
        spec = SPECS[mode]
        cfg = R.validate(body.get("config") or R.load(s, spec["config"]).to_dict(), spec["pairs"])
        model = lab.costs_model(body)
        costs = Costs(model)
        ds = s.get_desk()
        capital = float(body.get("capital") or ds.capital)
        compound = bool(body.get("compound", ds.compound))
        out = {"period": body.get("period", "6m"), "capital": capital, "compound": compound, "costs": model}
        for label, c in (("config", cfg), ("default", default_cfg(spec))):
            q, etf, bull, bear = _sim_data(spec, c.leverage)
            out.setdefault("measured", lab.prepare_costs(model, [bull, bear]))
            start, end = lab.period_dates(sorted(q), body.get("period"), "6m")
            res = R.simulate(q, etf, bull, bear, start, end, c, capital=capital, compound=compound, costs=costs)
            out[label] = lab.report(res, capital, compound, start, end, spec["und"], f"{bull} / {bear or '—'}", q,
                                    s if label == "config" else None, {"cfg": c.to_dict(), "costs": model})
        q, etf, bull, bear = _sim_data(spec, cfg.leverage)
        days = sorted(q)
        full = R.simulate(q, etf, bull, bear, days[0], days[-1], cfg, capital=100.0, compound=False, costs=costs)
        val = split_check(full["trades"], full["daily"], days[-1])
        w = windows(full["daily"], full["trades"])
        wv, wwhy = window_verdict(w)
        out["validation"] = {**val, "windows": {**w, "verdict": wv, "why": wwhy}}
        out["same"] = cfg.to_dict() == default_cfg(spec).to_dict()
        return out

    @app.post("/api/v2/simulate/{mode}/replay")
    def replay(mode: str, body: dict = Body(...)):
        """Un día simulado con la zona de cada comprobación, las decisiones y las operaciones."""
        from . import lab
        from .costs import Costs
        s = _mode(mode)
        spec = SPECS[mode]
        cfg = R.validate(body.get("config") or R.load(s, spec["config"]).to_dict(), spec["pairs"])
        q, etf, bull, bear = _sim_data(spec, cfg.leverage)
        try:
            day = date.fromisoformat(str(body.get("day")))
        except ValueError:
            raise HTTPException(400, "Fecha no válida.") from None
        if day not in q:
            raise HTTPException(404, "No hay datos de ese día (fin de semana, festivo o fuera de la historia).")
        tr: dict = {}
        res = R.simulate(q, etf, bull, bear, day, day, cfg, capital=float(s.get_desk().capital), compound=False,
                         costs=Costs(lab.costs_model(body)), trace=tr)
        if not tr:
            raise HTTPException(400, "Ese día no se pudo simular (faltan días de historia antes).")
        view = lab.day_view(q, res, tr, day)
        view["overlays"] = lab.zone_lines(view)
        return view

    @app.post("/api/v2/simulate/{mode}/sensitivity")
    def sensitivity(mode: str, body: dict = Body(...)):
        """¿Aguanta la configuración si se retocan un poco sus números? (capital fijo, periodo elegido)."""
        from . import lab
        from .costs import Costs
        s = _mode(mode)
        spec = SPECS[mode]
        cfg = R.validate(body.get("config") or R.load(s, spec["config"]).to_dict(), spec["pairs"])
        costs = Costs(lab.costs_model(body))
        q, etf, bull, bear = _sim_data(spec, cfg.leverage)
        lab.prepare_costs(costs.model, [bull, bear])
        start, end = lab.period_dates(sorted(q), body.get("period"), "3y")
        capital = float(s.get_desk().capital)

        def run(v):
            return R.simulate(q, etf, bull, bear, start, end, v or cfg, capital=capital, compound=False, costs=costs)

        out = lab.sensitivity(run, R.variants(cfg), capital)
        return {**out, "from": start.isoformat(), "to": end.isoformat(), "period": body.get("period", "3y")}
