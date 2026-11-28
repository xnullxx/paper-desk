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
