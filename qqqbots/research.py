"""Investigación: optimizador con avance en el tiempo (walk-forward) y cartera de varios bots.

Las dos cosas hacen muchas simulaciones, así que corren como tareas en segundo plano (jobs) con su progreso.

Walk-forward: para 1 o 2 números de la estrategia se prueba una rejilla de valores (×0,5 … ×1,5). Se avanza por la
historia en tramos: con los 2 años anteriores se elige la combinación con mejor Sharpe y se aplica a los 6 meses
siguientes, que esa combinación no ha visto. Juntando esos tramos "no vistos" sale el resultado honesto de optimizar,
que se compara con no tocar nada (la configuración actual) y con la mejor combinación vista a toro pasado.
"""
from __future__ import annotations

import itertools
import math
import secrets
import threading
import time
from datetime import date, timedelta

from .metrics import correlation

_JOBS: dict = {}
_LOCK = threading.Lock()
GRID = [0.5, 0.75, 1.0, 1.25, 1.5]


# ============================================================================= tareas en segundo plano

def start_job(fn, label: str) -> str:
    """Lanza fn(progress) en un hilo. progress(fracción, texto)."""
    jid = secrets.token_hex(6)
    job = {"id": jid, "label": label, "status": "running", "progress": 0.0, "msg": "empezando…", "result": None,
           "error": None, "started": time.time()}
    with _LOCK:
        old = sorted(_JOBS.values(), key=lambda j: j["started"])[:-20]
        for j in old:
            _JOBS.pop(j["id"], None)
        _JOBS[jid] = job

    def progress(f: float, msg: str = "") -> None:
        job["progress"] = round(max(0.0, min(1.0, f)), 3)
        if msg:
            job["msg"] = msg

    def run():
        try:
            job["result"] = fn(progress)
            job["status"] = "done"
            job["progress"] = 1.0
        except Exception as e:  # noqa: BLE001
            job["status"] = "error"
            job["error"] = f"{type(e).__name__}: {str(e)[:200]}"

    threading.Thread(target=run, daemon=True, name=f"job-{jid}").start()
    return jid


def get_job(jid: str) -> dict | None:
    j = _JOBS.get(jid)
    return {k: v for k, v in j.items()} if j else None


# ============================================================================= walk-forward

def _sharpe(pnls: list[float]) -> float | None:
    n = len(pnls)
    if n < 20:
        return None
    m = sum(pnls) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in pnls) / (n - 1))
    return m / sd * math.sqrt(252) if sd else None


def _months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    return date(d.year + y, m + 1, min(d.day, 28))


def grid_values(p: dict) -> list:
    out = []
    for f in GRID:
        v = p["base"] * f
        v = int(round(v)) if p["is_int"] else round(v, 4)
        v = min(p["hi"], max(p["lo"], v))
        if v not in out:
            out.append(v)
    return out


def walk_forward(run, params: list[dict], progress, train_months: int = 24, test_months: int = 6) -> dict:
    """run(valores o None) -> resultado de simulate (toda la historia, capital fijo). params: 1 o 2 de param_space."""
    grids = [grid_values(p) for p in params]
    combos = list(itertools.product(*grids))
    base_vals = tuple(p["base"] for p in params)
    if base_vals not in combos:
        combos.append(base_vals)
    results = {}
    for i, combo in enumerate(combos):
        progress(i / (len(combos) + 1) * 0.95, f"simulando la combinación {i + 1} de {len(combos)}")
        res = run(combo)
        results[combo] = ({x["day"]: x["pnl"] for x in res["daily"]}, [t["day"] for t in res["trades"]])
    days = sorted(results[base_vals][0])
    if not days:
        raise RuntimeError("la simulación no devolvió días")
    first, last = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    steps, oos = [], {"opt": 0.0, "base": 0.0}
    t0 = _months(first, train_months)
    while t0 < last:
        t1 = min(_months(t0, test_months), last + timedelta(days=1))
        a, b0, b1 = _months(t0, -train_months).isoformat(), t0.isoformat(), t1.isoformat()
        best, best_s = None, None
        for combo, (pnl, tdays) in results.items():
            train = [v for d, v in pnl.items() if a <= d < b0]
            ntr = sum(1 for d in tdays if a <= d < b0)
            s = _sharpe(train)
            if s is None or ntr < 10:
                continue
            if best_s is None or s > best_s + 1e-9 or (abs(s - best_s) <= 1e-9 and combo == base_vals):
                best, best_s = combo, s
        test_base = sum(v for d, v in results[base_vals][0].items() if b0 <= d < b1)
        test_opt = sum(v for d, v in results[best][0].items() if b0 <= d < b1) if best else 0.0
        oos["opt"] += test_opt
        oos["base"] += test_base
        steps.append({"train": f"{a[:7]} → {b0[:7]}", "test": f"{b0[:7]} → {b1[:7]}",
                      "chosen": list(best) if best else None, "train_sharpe": round(best_s, 2) if best_s is not None else None,
                      "test_pnl": round(test_opt, 2), "base_pnl": round(test_base, 2)})
        t0 = t1
    oos_start = _months(first, train_months).isoformat()
    hind = {c: sum(v for d, v in r[0].items() if d >= oos_start) for c, r in results.items()}
    best_hind = max(hind, key=hind.get)
    diff = oos["opt"] - oos["base"]
    if not steps:
        verdict, why = "pocos datos", "No hay historia suficiente para avanzar por tramos."
    elif diff > 0.1 * abs(oos["base"]) and oos["opt"] > 0:
        verdict, why = "ayuda", "Reoptimizar cada 6 meses habría ganado más que dejar la configuración fija en los tramos no vistos."
    elif diff < -0.1 * abs(oos["base"]) or oos["opt"] <= 0 < oos["base"]:
        verdict, why = "empeora", "Optimizar los números con el pasado reciente habría ganado MENOS en lo no visto: lo que se ajusta al pasado no se repite."
    else:
        verdict, why = "da igual", "Optimizar o no da casi lo mismo en los tramos no vistos: la configuración actual vale."
    progress(1.0, "listo")
    return {"params": [p["label"] for p in params], "grids": grids, "steps": steps,
            "oos_opt": round(oos["opt"], 2), "oos_base": round(oos["base"], 2),
            "hindsight": {"values": list(best_hind), "pnl": round(hind[best_hind], 2)},
            "verdict": verdict, "why": why, "combos": len(combos)}


# ============================================================================= cartera de bots

def portfolio(series: dict[str, dict], progress=None) -> dict:
    """series: {nombre: {"daily": [{"day","pnl"}], "capital": $, "color"}} (capital fijo). Junta los bots, mide cuánto
    se parecen (correlación de su resultado diario) y compara repartir el capital igual o según su riesgo."""
    names = list(series)
    days = sorted({x["day"] for s in series.values() for x in s["daily"]})
    pnl = {n: [dict((x["day"], x["pnl"]) for x in series[n]["daily"]).get(d, 0.0) for d in days] for n in names}
    capital = {n: series[n]["capital"] for n in names}
    total_cap = sum(capital.values())
    sds = {}
    for n in names:
        r = [p / capital[n] for p in pnl[n]] if capital[n] else []
        m = sum(r) / len(r) if r else 0
        sds[n] = math.sqrt(sum((x - m) ** 2 for x in r) / max(1, len(r) - 1)) if r else 0
    inv = {n: (1 / sds[n] if sds[n] else 0) for n in names}
    tot_inv = sum(inv.values()) or 1
    weights = {n: inv[n] / tot_inv * len(names) for n in names}  # mismo capital total, más a los bots menos movidos

    def combine(w):
        out = []
        for i in range(len(days)):
            out.append(sum(pnl[n][i] * w[n] for n in names))
        return out

    def summary(daily_pnl, cap):
        eq = peak = cap
        dd = 0.0
        curve = []
        for d, p in zip(days, daily_pnl):
            eq += p
            peak = max(peak, eq)
            dd = min(dd, eq / peak - 1 if peak else 0)
            curve.append({"day": d, "capital": round(eq, 2)})
        return {"pnl": round(sum(daily_pnl), 2), "pct": round(sum(daily_pnl) / cap, 4) if cap else None,
                "sharpe": round(_sharpe(daily_pnl), 2) if _sharpe(daily_pnl) is not None else None,
                "max_dd_pct": round(dd, 4), "curve": curve}

    equal = summary(combine({n: 1.0 for n in names}), total_cap)
    risk = summary(combine(weights), total_cap)
    bots = [{"name": n, "color": series[n].get("color"), "capital": capital[n], **{k: v for k, v in summary(pnl[n], capital[n]).items() if k != "curve"},
             "weight": round(weights[n], 2)} for n in names]
    corr = [[(1.0 if a == b else correlation(pnl[a], pnl[b])) for b in names] for a in names]
    pairs = [corr[i][j] for i in range(len(names)) for j in range(i + 1, len(names)) if corr[i][j] is not None]
    avg_c = round(sum(pairs) / len(pairs), 3) if pairs else None
    if avg_c is None:
        note = "Con un solo bot no hay nada que combinar."
    elif avg_c > 0.6:
        note = "Los bots se mueven casi igual: juntarlos apenas reparte el riesgo (ganan y pierden los mismos días)."
    elif avg_c > 0.3:
        note = "Se parecen bastante: juntarlos reparte algo el riesgo, pero no mucho."
    else:
        note = "Se mueven de forma bastante distinta: juntarlos reparte el riesgo y suaviza la curva."
    return {"names": names, "from": days[0] if days else None, "to": days[-1] if days else None, "bots": bots,
            "corr": corr, "avg_corr": avg_c, "note": note, "equal": equal, "risk": risk, "capital": total_cap}
