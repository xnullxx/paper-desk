"""Métricas de una simulación (además de las básicas de _sim_summary): ratio de Sharpe y de Sortino, rentabilidad
anual, volatilidad, exposición, y resultados por tramos de 6 meses (robustez en el tiempo)."""
from __future__ import annotations

import math
from collections import defaultdict


def performance(daily: list[dict], trades: list[dict], capital: float, compound: bool) -> dict:
    """`daily` = [{"day", "pnl"}] de TODOS los días simulados (también los que no operó)."""
    if not daily:
        return {}
    eq, rets = capital, []
    for d in daily:
        base = eq if compound else capital
        rets.append(d["pnl"] / base if base > 0 else 0.0)
        eq += d["pnl"]
    n = len(rets)
    m = sum(rets) / n
    sd = math.sqrt(sum((r - m) ** 2 for r in rets) / max(1, n - 1))
    down = [r for r in rets if r < 0]
    dsd = math.sqrt(sum(r * r for r in down) / n) if down else 0.0
    years = n / 252
    total = (eq / capital - 1) if capital else 0.0
    if compound:
        annual = (eq / capital) ** (1 / years) - 1 if years > 0 and eq > 0 else None
    else:
        annual = total / years if years > 0 else None
    trade_days = {t["day"] for t in trades}
    pnls = [t["pnl"] for t in trades]
    wins, losses = [p for p in pnls if p > 0], [p for p in pnls if p <= 0]
    return {
        "sharpe": round(m / sd * math.sqrt(252), 2) if sd else None,
        "sortino": round(m / dsd * math.sqrt(252), 2) if dsd else None,
        "annual_pct": round(annual, 4) if annual is not None else None,
        "vol_pct": round(sd * math.sqrt(252), 4),
        "exposure": round(len(trade_days) / n, 3),
        "days": n,
        "best_day": round(max(d["pnl"] for d in daily), 2),
        "worst_day": round(min(d["pnl"] for d in daily), 2),
        "avg_win": round(sum(wins) / len(wins), 2) if wins else None,
        "avg_loss": round(sum(losses) / len(losses), 2) if losses else None,
        "expectancy": round(sum(pnls) / len(pnls), 3) if pnls else None,
    }


def windows(daily: list[dict], trades: list[dict], months: int = 6) -> dict:
    """Resultado por tramos consecutivos de `months` meses (capital fijo). Mide si gana de forma repartida en el
    tiempo o solo en un trozo concreto."""
    by = defaultdict(lambda: {"pnl": 0.0, "n": 0, "days": 0})

    def key(day: str) -> str:
        y, mth = int(day[:4]), int(day[5:7])
        k = (mth - 1) // months
        return f"{y}-S{k + 1}" if months == 6 else f"{y}-{k * months + 1:02d}"

    for d in daily:
        by[key(d["day"])]["days"] += 1
        by[key(d["day"])]["pnl"] += d["pnl"]
    for t in trades:
        by[key(t["day"])]["n"] += 1
    rows = [{"period": k, "pnl": round(v["pnl"], 2), "n": v["n"]} for k, v in sorted(by.items()) if v["days"] >= 20]
    if not rows:
        return {"rows": [], "pos": 0, "total": 0}
    pos = sum(r["pnl"] > 0 for r in rows)
    pnls = [r["pnl"] for r in rows]
    tot = sum(pnls)
    best = max(pnls)
    return {"rows": rows, "pos": pos, "total": len(rows), "pos_pct": round(pos / len(rows), 3),
            "worst": min(pnls), "best": best,
            # parte de la ganancia total que viene del mejor tramo (1 = toda; si es alta, depende de un solo periodo)
            "best_share": round(best / tot, 3) if tot > 0 else None}


def window_verdict(w: dict) -> tuple[str, str]:
    if not w.get("total"):
        return "pocos datos", "No hay suficientes tramos de 6 meses para juzgarlo."
    p, share = w["pos_pct"], w.get("best_share")
    if p >= 0.7 and (share is None or share <= max(0.5, 1.5 / w["total"])):
        return "constante", f"Gana en {w['pos']} de {w['total']} tramos de 6 meses: el resultado está repartido en el tiempo."
    if p >= 0.5:
        return "irregular", f"Gana en {w['pos']} de {w['total']} tramos de 6 meses" + (
            f"; el mejor tramo aporta el {share * 100:.0f} % de la ganancia total." if share and share >= 0.5 else ".")
    return "inestable", f"Solo gana en {w['pos']} de {w['total']} tramos de 6 meses."


# ============================================================================= Monte Carlo

def daily_returns(daily: list[dict], capital: float, compound: bool) -> list[float]:
    eq, out = capital, []
    for d in daily:
        base = eq if compound else capital
        out.append(d["pnl"] / base if base > 0 else 0.0)
        eq += d["pnl"]
    return out


def monte_carlo(rets: list[float], capital: float, runs: int = 500, seed: int = 7) -> dict | None:
    """Repite el periodo `runs` veces sacando los días al azar (con repetición) de los reales y reinvirtiendo: da una
    idea de lo que podría haber pasado con la misma estrategia y otra suerte en el orden de los días."""
    import random
    n = len(rets)
    if n < 20:
        return None
    rnd = random.Random(seed)
    finals, dds = [], []
    for _ in range(runs):
        eq = peak = 1.0
        dd = 0.0
        for r in rnd.choices(rets, k=n):
            eq *= 1 + r
            if eq > peak:
                peak = eq
            elif eq / peak - 1 < dd:
                dd = eq / peak - 1
        finals.append(eq)
        dds.append(dd)
    finals.sort()
    dds.sort()

    def q(xs, f):
        return xs[min(len(xs) - 1, max(0, int(f * len(xs))))]

    return {"runs": runs, "days": n,
            "final_p5": round(capital * q(finals, 0.05), 2), "final_p50": round(capital * q(finals, 0.5), 2),
            "final_p95": round(capital * q(finals, 0.95), 2),
            "dd_p50": round(q(dds, 0.5), 4), "dd_p95": round(q(dds, 0.05), 4),  # la peor caída en 1 de cada 20 casos
            "prob_loss": round(sum(f < 1 for f in finals) / runs, 3),
            "prob_dd30": round(sum(d <= -0.30 for d in dds) / runs, 3),
            "prob_half": round(sum(f < 0.5 for f in finals) / runs, 3)}


# ============================================================================= tipos de día

def day_types(und: dict, daily: list[dict], trades: list[dict]) -> list[dict]:
    """Resultado según el tipo de día del índice: con tendencia o en rango, muy movido o tranquilo, con hueco."""
    from datetime import date as _date
    dates = sorted(und)
    idx = {d: i for i, d in enumerate(dates)}
    ranges = {}
    for d in dates:
        q = und[d]
        hs = [x for x in q.h[:q.n] if x is not None]
        ls = [x for x in q.l[:q.n] if x is not None]
        if hs and ls and q.open:
            ranges[d] = (max(hs) - min(ls)) / q.open
    trades_by = defaultdict(list)
    for t in trades:
        trades_by[t["day"]].append(t["pnl"])
    groups = defaultdict(lambda: {"days": 0, "pnl": 0.0, "n": 0, "wins": 0})
    for x in daily:
        d = _date.fromisoformat(x["day"])
        if d not in idx or d not in ranges:
            continue
        q = und[d]
        hs = [y for y in q.h[:q.n] if y is not None]
        ls = [y for y in q.l[:q.n] if y is not None]
        last, op = q.last, q.open
        rng = max(hs) - min(ls)
        trend = abs(last - op) / rng >= 0.5 if rng else False
        past = [ranges[dates[j]] for j in range(max(0, idx[d] - 20), idx[d]) if dates[j] in ranges]
        med = sorted(past)[len(past) // 2] if past else None
        vol = None if not med else ("muy movido" if ranges[d] > 1.3 * med else "tranquilo" if ranges[d] < 0.8 * med else "normal")
        prev = und[dates[idx[d] - 1]].last if idx[d] else None
        gap = bool(prev) and abs(op / prev - 1) > 0.005
        tags = ["con tendencia" if trend else "en rango"] + ([f"día {vol}"] if vol else []) + (["con hueco de apertura"] if gap else [])
        for tg in tags:
            g = groups[tg]
            g["days"] += 1
            g["pnl"] += x["pnl"]
            g["n"] += len(trades_by[x["day"]])
            g["wins"] += sum(p > 0 for p in trades_by[x["day"]])
    order = ["con tendencia", "en rango", "día muy movido", "día normal", "día tranquilo", "con hueco de apertura"]
    return [{"type": k, "days": groups[k]["days"], "pnl": round(groups[k]["pnl"], 2), "n": groups[k]["n"],
             "per_day": round(groups[k]["pnl"] / groups[k]["days"], 3) if groups[k]["days"] else 0,
             "win_rate": round(groups[k]["wins"] / groups[k]["n"], 3) if groups[k]["n"] else None}
            for k in order if groups[k]["days"]]


# ============================================================================= análisis de las operaciones

def trade_analysis(trades: list[dict]) -> dict:
    """Cuánto fue en contra (MAE) y a favor (MFE) cada operación, y resultados por hora de entrada y día de la semana."""
    from datetime import date as _date
    if not trades:
        return {}
    wins = [t for t in trades if t["pnl"] > 0]
    loss = [t for t in trades if t["pnl"] <= 0]

    def avg(xs):
        return round(sum(xs) / len(xs), 4) if xs else None

    gave_back = [t for t in loss if (t.get("mfe") or 0) >= 0.01]
    hours = defaultdict(lambda: [0, 0.0, 0])
    days = defaultdict(lambda: [0, 0.0, 0])
    names = ["lunes", "martes", "miércoles", "jueves", "viernes"]
    for t in trades:
        h = 9 + (30 + t["k"] + 1) // 60
        hours[h][0] += 1
        hours[h][1] += t["pnl"]
        hours[h][2] += t["pnl"] > 0
        wd = _date.fromisoformat(t["day"]).weekday()
        if wd < 5:
            days[names[wd]][0] += 1
            days[names[wd]][1] += t["pnl"]
            days[names[wd]][2] += t["pnl"] > 0
    return {
        "mae_win": avg([t.get("mae") or 0 for t in wins]), "mae_loss": avg([t.get("mae") or 0 for t in loss]),
        "mfe_win": avg([t.get("mfe") or 0 for t in wins]), "mfe_loss": avg([t.get("mfe") or 0 for t in loss]),
        "gave_back": len(gave_back), "losses": len(loss),
        "by_hour": [{"label": f"{h}:00–{h + 1}:00", "n": v[0], "pnl": round(v[1], 2), "win_rate": round(v[2] / v[0], 3)}
                    for h, v in sorted(hours.items())],
        "by_weekday": [{"label": k, "n": days[k][0], "pnl": round(days[k][1], 2), "win_rate": round(days[k][2] / days[k][0], 3)}
                       for k in names if days[k][0]],
    }


# ============================================================================= Sharpe ajustado por el número de pruebas

def _phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _phi_inv(p: float) -> float:
    """Inversa de la normal (Acklam): suficiente para p entre 1e-10 y 1 − 1e-10."""
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02, 1.383577518672690e+02,
         -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02, 6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00, -2.549732539343734e+00,
         4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00, 3.754408661907416e+00]
    pl = 0.02425
    if p < pl:
        q = math.sqrt(-2 * math.log(p))
        return (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    if p > 1 - pl:
        return -_phi_inv(1 - p)
    q = p - 0.5
    r = q * q
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def deflated_sharpe(rets: list[float], trials: int, sr_var: float | None = None) -> dict | None:
    """Probabilidad de que el Sharpe sea real (> 0) teniendo en cuenta cuántas variantes se han probado
    (Bailey y López de Prado, 2014). Con muchas pruebas, la mejor sale buena por suerte: este número lo corrige."""
    t = len(rets)
    if t < 30:
        return None
    m = sum(rets) / t
    sd = math.sqrt(sum((r - m) ** 2 for r in rets) / (t - 1))
    if not sd:
        return None
    sr = m / sd
    skew = sum((r - m) ** 3 for r in rets) / t / sd ** 3
    kurt = sum((r - m) ** 4 for r in rets) / t / sd ** 4
    n = max(1, trials)
    var = sr_var if sr_var else 1.0 / t  # sin historial de pruebas: la varianza de un Sharpe estimado
    g = 0.5772156649
    sr0 = 0.0 if n == 1 else math.sqrt(var) * ((1 - g) * _phi_inv(1 - 1 / n) + g * _phi_inv(1 - 1 / (n * math.e)))
    den = 1 - skew * sr + (kurt - 1) / 4 * sr * sr
    if den <= 0:
        return None
    psr = _phi((sr - sr0) * math.sqrt(t - 1) / math.sqrt(den))
    return {"trials": n, "sharpe_annual": round(sr * math.sqrt(252), 2), "threshold_annual": round(sr0 * math.sqrt(252), 2),
            "prob": round(psr, 3)}


def correlation(a: list[float], b: list[float]) -> float | None:
    n = min(len(a), len(b))
    if n < 10:
        return None
    a, b = a[:n], b[:n]
    ma, mb = sum(a) / n, sum(b) / n
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((y - mb) ** 2 for y in b)
    if not va or not vb:
        return None
    return round(sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb), 3)
