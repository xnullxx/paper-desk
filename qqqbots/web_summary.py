"""Datos del Resumen: capital total día a día, resultado de hoy / semana / mes / desde el inicio y la comparación con
haber comprado QQQ con el mismo dinero.

    GET /api/v2/summary

Solo cuenta dinero de la cuenta paper: las operaciones de los bots en "solo avisar" (virtuales) van aparte. El valor de
un bot es su capital inicial más lo ganado o perdido, reinvierta o no.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, timedelta

from fastapi import FastAPI

from . import config

log = logging.getLogger("qqqbots")
BENCH = "QQQ"


def build(bots: list[dict], bench: dict[date, float], today: date) -> dict:
    """bots = [{"mode", "name", "color", "capital", "trades", "unreal"}] (trades: filas de la base de ese bot);
    bench = {fecha: cierre} del índice con el que se compara (ajustado), o {}."""
    start = round(sum(b["capital"] for b in bots), 2)
    unreal = round(sum(b["unreal"] for b in bots), 2)
    by_day: dict[date, float] = defaultdict(float)
    closed, virtual, per_bot = [], 0, []
    for b in bots:
        mine: dict[date, float] = defaultdict(float)
        count: dict[date, int] = defaultdict(int)
        ps: list[float] = []
        for t in b["trades"]:
            if t["status"] != "closed":
                continue
            if t.get("kind") == "virtual":
                virtual += 1
                continue
            d, p = date.fromisoformat(t["day"]), t["pnl"] or 0.0
            mine[d] += p
            count[d] += 1
            ps.append(p)
            by_day[d] += p
            closed.append((d, p))
        eq, pts, top, down = b["capital"], [round(b["capital"], 2)], b["capital"], 0.0
        for d in sorted(mine):
            eq += mine[d]
            pts.append(round(eq, 2))
            top = max(top, eq)
            down = min(down, eq / top - 1 if top else 0.0)
        if b["unreal"]:
            pts.append(round(eq + b["unreal"], 2))
        per_bot.append({"mode": b["mode"], "name": b["name"], "color": b["color"], "capital": round(b["capital"], 2),
                        "value": round(eq + b["unreal"], 2), "spark": pts[-60:],
                        "daily": [[d.isoformat(), round(mine[d], 2), count[d]] for d in sorted(mine)],
                        "n": len(ps), "wins": sum(p > 0 for p in ps), "avg": round(sum(ps) / len(ps), 2) if ps else None,
                        "best": round(max(ps), 2) if ps else None, "worst": round(min(ps), 2) if ps else None,
                        "pf": round(sum(p for p in ps if p > 0) / -sum(p for p in ps if p < 0), 2) if any(p < 0 for p in ps) else None,
                        "days": len(mine), "green_days": sum(v > 0 for v in mine.values()), "max_dd_pct": round(down, 4)})
    realized = sum(by_day.values())
    total = round(start + realized + unreal, 2)
    first = min(by_day) if by_day else None

    def before(d: date) -> float:
        """Capital al empezar el día d."""
        return start + sum(p for x, p in by_day.items() if x < d)

    bdays = sorted(x for x in bench if x <= today)

    def bench_pct(d: date) -> float | None:
        """Cuánto ha hecho el índice desde el cierre anterior al día d hasta el último cierre."""
        prev = [x for x in bdays if x < d]
        if not prev or bdays[-1] < d or not bench[prev[-1]]:
            return None
        return round(bench[bdays[-1]] / bench[prev[-1]] - 1, 4)

    def period(label: str, d: date | None) -> dict:
        if d is None:
            return {"key": label, "from": None, "pnl": unreal, "pct": unreal / start if start else 0.0, "n": 0, "wins": 0,
                    "bench": None}
        ps = [p for x, p in closed if x >= d]
        pnl, base = round(sum(ps) + unreal, 2), before(d)
        return {"key": label, "from": d.isoformat(), "pnl": pnl, "pct": round(pnl / base, 4) if base else 0.0, "n": len(ps),
                "wins": sum(p > 0 for p in ps), "bench": bench_pct(d)}

    periods = [period("today", today), period("week", today - timedelta(days=today.weekday())),
               period("month", today.replace(day=1)), period("all", first)]
    curve, peak, dd = [], start, 0.0
    if first:
        days = sorted({x for x in bdays if x >= first} | set(by_day) | {today})
        prev = [x for x in bdays if x < first]
        base = bench[prev[-1]] if prev else None
        origin = prev[-1] if prev else first - timedelta(days=1)
        curve.append({"day": origin.isoformat(), "value": start, "bench": start if base else None})
        eq, last = start, base
        for d in days:
            eq += by_day.get(d, 0.0)
            v = eq + (unreal if d == today else 0.0)
            last = bench.get(d, last)
            peak = max(peak, v)
            dd = min(dd, v / peak - 1 if peak else 0.0)
            curve.append({"day": d.isoformat(), "value": round(v, 2), "bench": round(start * last / base, 2) if base and last else None})
    return {"today": today.isoformat(), "start": start, "total": total, "unreal": unreal, "pnl": round(total - start, 2),
            "pct": round((total - start) / start, 4) if start else 0.0, "n": len(closed), "wins": sum(p > 0 for _, p in closed),
            "max_dd_pct": round(dd, 4), "first_day": first.isoformat() if first else None, "virtual": virtual,
            "periods": periods, "curve": curve, "bots": per_bot, "bench_sym": BENCH,
            "best_day": round(max(by_day.values()), 2) if by_day else None,
            "worst_day": round(min(by_day.values()), 2) if by_day else None,
            "green_days": sum(v > 0 for v in by_day.values()), "days": len(by_day)}


def collect(st) -> list[dict]:
    """Los bots que salen en el Resumen (los mismos que en /api/v2/overview)."""
    from . import custom_bots as CB
    from .noise_live import SPECS
    from .web_noise import bot_meta
    modes = list(SPECS)
    for b in CB.load_all():
        if b.get("active") or (st(b["id"]).statuses().get(b["name"], {}) or {}).get("position"):
            modes.append(b["id"])
    out = []
    for m in modes:
        s = st(m)
        spec, ds = bot_meta(s, m)["spec"], s.get_desk()
        pos = (s.statuses().get(spec["name"], {}) or {}).get("position")
        out.append({"mode": m, "name": spec["name"], "color": spec["color"], "capital": float(ds.capital),
                    "trades": [t for t in s.trades() if t["bot"] == spec["name"]],
                    "unreal": 0.0 if ds.signals_only else float((pos or {}).get("unreal") or 0.0)})
    return out


def register(app: FastAPI, st) -> None:
    @app.get("/api/v2/summary")
    def summary():
        from . import market
        try:
            bench = {d: x[3] for d, x in market.daily(BENCH).items()}
        except Exception as e:  # noqa: BLE001  sin comparación el Resumen funciona igual
            log.warning("Comparación con %s no disponible: %s", BENCH, e)
            bench = {}
        return build(collect(st), bench, datetime.now(config.ET).date())
