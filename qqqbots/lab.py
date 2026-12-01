"""Laboratorio de simulación para el panel: periodo, informe completo (métricas, comparación con comprar y mantener)
y prueba de sensibilidad. Lo usan el creador de bots (web_custom) y el editor de los bots fijos (web_noise)."""
from __future__ import annotations

import logging
from datetime import timedelta

from . import market
from .costs import MODELS
from .metrics import performance

log = logging.getLogger("qqqbots")
PERIODS = {"1m": 1, "3m": 3, "6m": 6, "1y": 12, "3y": 36, "10y": 120}


def costs_model(body: dict) -> str:
    m = body.get("costs")
    return m if m in MODELS else "realista"


def prepare_costs(model: str, symbols) -> list[dict]:
    """Con el modelo "medido", mide las horquillas que falten de esos ETFs (tarda unos segundos la primera vez).
    Devuelve lo medido de cada uno, para enseñarlo: [{"sym", "bps", "at", "n"}] (bps None = sin datos: usa la realista)."""
    if model != "medido":
        return []
    from . import spreads
    from .costs import bps_of
    got = spreads.ensure([s for s in symbols if s])
    return [{"sym": s, "bps": e["bps"] if e else None, "at": e["at"] if e else None, "n": e["n"] if e else 0, "assumed": bps_of(s)} for s, e in got.items()]


def period_dates(days: list, period: str | None, default: str = "1y"):
    months = PERIODS.get(period or default, PERIODS[default])
    end = days[-1]
    return max(days[0], end - timedelta(days=round(months * 30.44))), end


def report(res: dict, capital: float, compound: bool, start, end, und: str, etfs: str, und_days: dict | None = None,
           store=None, key=None) -> dict:
    """Resumen de una simulación + métricas de riesgo + comparación con comprar y mantener el índice + Monte Carlo,
    tipos de día, análisis de las operaciones y (si se da `store`/`key`) el Sharpe ajustado por el número de pruebas."""
    from .metrics import daily_returns, day_types, monte_carlo, trade_analysis
    from .web_noise import _sim_summary
    out = {**_sim_summary(res, capital, compound), "from": start.isoformat(), "to": end.isoformat(), "etfs": etfs}
    out["metrics"] = performance(res.get("daily", []), res["trades"], capital, compound)
    rets = daily_returns(res.get("daily", []), capital, compound)
    out["monte_carlo"] = monte_carlo(rets, capital)
    out["day_types"] = day_types(und_days, res.get("daily", []), res["trades"]) if und_days else []
    out["analysis"] = trade_analysis(res["trades"])
    if store is not None and key is not None:
        out["trials"] = record_trial(store, key, rets)
    try:
        bh = market.buy_and_hold(und, start, end, capital)
    except Exception as e:  # noqa: BLE001  sin velas diarias: el informe sale igual, sin comparación
        log.warning("Comprar y mantener %s no disponible: %s", und, e)
        bh = None
    out["benchmark"] = bh
    out["trades_tail"] = [{"day": t["day"], "side": t["side"], "etf": t["etf"], "buy": t["buy"], "sell": t["sell"],
                           "pnl": round(t["pnl"], 2), "reason": t["reason"]} for t in res["trades"][-40:]][::-1]
    return out


def record_trial(store, key, rets: list[float]) -> dict | None:
    """Apunta esta prueba (reglas + costes) en la base del bot y calcula el Sharpe ajustado por el número de variantes
    distintas probadas hasta ahora."""
    import hashlib
    import json as _json
    import math

    from .metrics import deflated_sharpe
    h = hashlib.sha1(_json.dumps(key, sort_keys=True, default=str).encode()).hexdigest()[:16]
    try:
        log_ = _json.loads(store.get_meta("simlog") or "[]")
    except ValueError:
        log_ = []
    n = len(rets)
    sr = None
    if n > 1:
        m = sum(rets) / n
        sd = math.sqrt(sum((r - m) ** 2 for r in rets) / (n - 1))
        sr = m / sd if sd else None
    log_ = [x for x in log_ if x.get("h") != h] + [{"h": h, "sr": sr}]
    store.set_meta("simlog", _json.dumps(log_[-500:]))
    srs = [x["sr"] for x in log_ if x.get("sr") is not None]
    var = None
    if len(srs) >= 2:
        mu = sum(srs) / len(srs)
        var = sum((x - mu) ** 2 for x in srs) / (len(srs) - 1) or None
    d = deflated_sharpe(rets, len(log_), var)
    return {**(d or {}), "trials": len(log_)}


ACT_TEXT = {"open": "abre", "close": "cierra", "hold": "mantiene la operación", "inside": "dentro de la zona: no hace nada",
            "filled": "el precio volvió al nivel: ENTRA", "filled_limit": "la orden límite entró", "expired": "el precio no llegó a tiempo: no entra"}


def act_text(acts: list) -> str:
    parts = []
    for act, arg in acts:
        if act == "open":
            parts.append("COMPRA" if arg == "CALL" else "APUESTA A LA BAJA")
        elif act == "close":
            parts.append(f"cierra ({arg})")
        elif act in ("idle", "skip"):
            parts.append(("no abre: " if act == "skip" else "") + str(arg))
        else:
            parts.append(ACT_TEXT.get(act, act))
    return " · ".join(parts)


def day_view(und: dict, res: dict, trace: dict, day, overlays: list | None = None) -> dict:
    """Todo lo necesario para dibujar un día simulado: velas del índice, decisiones, entradas/salidas y líneas."""
    import calendar
    from datetime import datetime, time

    q = und[day]
    base = datetime.combine(day, time(9, 30))

    def ct(k: int) -> int:
        return calendar.timegm((base + timedelta(minutes=k)).timetuple())

    bars = [{"time": ct(k), "open": q.o[k], "high": q.h[k], "low": q.l[k], "close": q.c[k]}
            for k in range(q.n) if q.c[k] is not None and q.o[k] is not None]
    checks = [{"time": ct(c["k"]), "hhmm": (base + timedelta(minutes=c["k"] + 1)).strftime("%H:%M"),
               "price": round(c["price"], 2) if c.get("price") else None, "text": act_text(c["acts"]),
               "zone": [round(c["lb"], 2), round(c["ub"], 2)] if c.get("lb") else None} for c in trace.get("checks", [])]
    trades = [t for t in res["trades"] if t["day"] == day.isoformat()]
    markers = []
    for t in trades:
        markers.append({"time": ct(t["k"] + 1), "kind": "in", "side": t["side"], "text": f"{t['etf']} {t['buy']:.2f}"})
        markers.append({"time": ct(t["exit_k"]), "kind": "out", "win": t["pnl"] >= 0, "text": f"{t['reason']} {t['pnl']:+.2f} $"})
    return {"day": day.isoformat(), "bars": bars, "checks": checks, "markers": sorted(markers, key=lambda m: m["time"]),
            "overlays": overlays or [], "pnl": round(sum(t["pnl"] for t in trades), 2),
            "trades": [{"side": t["side"], "etf": t["etf"], "buy": t["buy"], "sell": t["sell"], "pnl": round(t["pnl"], 2),
                        "reason": t["reason"], "in": (base + timedelta(minutes=t["k"] + 1)).strftime("%H:%M"),
                        "out": (base + timedelta(minutes=t["exit_k"] + 1)).strftime("%H:%M")} for t in trades]}


def zone_lines(view: dict) -> list:
    """Bots de zona de ruido: techo y suelo de cada comprobación como líneas escalonadas."""
    up = [{"time": c["time"], "value": c["zone"][1]} for c in view["checks"] if c["zone"]]
    lo = [{"time": c["time"], "value": c["zone"][0]} for c in view["checks"] if c["zone"]]
    return [{"label": "techo de la zona", "color": "#22c55e", "points": up, "step": True},
            {"label": "suelo de la zona", "color": "#f05252", "points": lo, "step": True}] if up else []


def ctx_lines(ctx, rules: dict, day) -> list:
    """Bots creados: las líneas de precio que usan sus reglas (medias, VWAP, Bollinger, zona…)."""
    import calendar
    import json as _json
    from datetime import datetime, time

    from . import custom_rules as CR
    colors = ["#facc15", "#a78bfa", "#34d399", "#fb923c", "#e879f9", "#60a5fa"]
    want, seen = [], set()
    ops = [o for _, c in CR.rule_conds(rules) for o in (c["left"], c["right"])]
    if (rules.get("entry") or {}).get("mode") == "pullback":
        ops.append(rules["entry"]["level"])
    for o in ops:
        key = _json.dumps(o, sort_keys=True)
        if CR.unit_of(o) == "price" and o["kind"] != "price" and not o.get("ago") and key not in seen:
            seen.add(key)
            want.append(o)
    base = datetime.combine(day, time(9, 30))
    out = []
    for i, o in enumerate(want[:6]):
        ser = ctx.series(o)
        pts = [{"time": calendar.timegm((base + timedelta(minutes=k)).timetuple()), "value": round(x, 4)}
               for k, x in enumerate(ser) if x is not None]
        out.append({"label": CR.operand_text(o), "color": colors[i % len(colors)], "points": pts})
    return out


def sensitivity(run, variants: list, capital: float) -> dict:
    """`run(reglas o None)` -> resultado de simulate (None = las reglas tal cual). Simula cada variante y resume si
    el resultado aguanta retoques pequeños de los números."""
    def row(res):
        pnls = [t["pnl"] for t in res["trades"]]
        gp, gl = sum(p for p in pnls if p > 0), -sum(p for p in pnls if p < 0)
        return {"pnl": round(res["realized"], 2), "n": len(pnls), "pf": round(gp / gl, 2) if gl else None}

    base = row(run(None))
    rows = [{"param": label, "change": tag, **row(run(v))} for label, tag, v in variants]
    b = base["pnl"]
    if not rows:
        verdict, why = "sin números", "Estas reglas no tienen números que se puedan retocar (stops, días, medias…)."
    elif b <= 0:
        verdict, why = "pierde", "La configuración base ya pierde en este periodo: la sensibilidad no la salva."
    else:
        keep = sum(r["pnl"] > 0 for r in rows)
        worst = min(r["pnl"] for r in rows)
        if keep == len(rows) and worst >= 0.5 * b:
            verdict, why = "robusta", "Con todos los retoques sigue ganando y ninguno baja el resultado a menos de la mitad."
        elif keep >= 0.75 * len(rows):
            verdict, why = "aceptable", f"Sigue ganando en {keep} de {len(rows)} retoques, pero algunos cambian bastante el resultado."
        else:
            verdict, why = "frágil", (f"Solo gana en {keep} de {len(rows)} retoques: el resultado depende de haber acertado "
                                      "con números muy concretos (probablemente suerte del pasado).")
    return {"base": base, "rows": rows, "verdict": verdict, "why": why, "capital": capital}
