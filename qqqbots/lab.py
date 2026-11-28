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


def period_dates(days: list, period: str | None, default: str = "1y"):
    months = PERIODS.get(period or default, PERIODS[default])
    end = days[-1]
    return max(days[0], end - timedelta(days=round(months * 30.44))), end


def report(res: dict, capital: float, compound: bool, start, end, und: str, etfs: str) -> dict:
    """Resumen de una simulación + métricas de riesgo + comparación con comprar y mantener el índice."""
    from .web_noise import _sim_summary
    out = {**_sim_summary(res, capital, compound), "from": start.isoformat(), "to": end.isoformat(), "etfs": etfs}
    out["metrics"] = performance(res.get("daily", []), res["trades"], capital, compound)
    try:
        bh = market.buy_and_hold(und, start, end, capital)
    except Exception as e:  # noqa: BLE001  sin velas diarias: el informe sale igual, sin comparación
        log.warning("Comprar y mantener %s no disponible: %s", und, e)
        bh = None
    out["benchmark"] = bh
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
