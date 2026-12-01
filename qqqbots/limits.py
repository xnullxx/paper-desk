"""Límites de pérdida por día, semana y mes (de toda la cuenta y de cada bot), apuestas repetidas entre bots, reparto del
dinero y bots que se alejan de su simulación. Solo cuentas; quien vende y pausa es engine.Risk."""
from __future__ import annotations

import json
import logging
import math
from datetime import date, timedelta

log = logging.getLogger("qqqbots")

PERIODS = ("day", "week", "month")
NAMES = {"day": "diaria", "week": "semanal", "month": "mensual"}
UNTIL = {"day": "Hoy ya no abren más operaciones", "week": "Esta semana ya no abren más operaciones",
         "month": "Este mes ya no abren más operaciones"}
SAME_BET = ("nada", "avisar", "bloquear")
CORR_MIN = 0.8


def period_start(day: date, kind: str) -> date:
    return day if kind == "day" else day - timedelta(days=day.weekday()) if kind == "week" else day.replace(day=1)


def period_key(day: date, kind: str) -> str:
    return period_start(day, kind).isoformat()


def realized(store, bot: str, since: date | None = None, virtual: bool = False) -> float:
    """Ganado o perdido por un bot en operaciones cerradas, solo de un tipo: las de "solo avisar" no son dinero."""
    return round(sum(t["pnl"] or 0 for t in store.trades(since.isoformat() if since else None)
                     if t["status"] == "closed" and t["bot"] == bot and (t["kind"] == "virtual") == virtual), 2)


def bot_pnl(trader, since: date) -> float:
    """Dinero de verdad: lo cerrado desde esa fecha más lo que lleva la operación abierta."""
    total = realized(trader.store, trader.name, since)
    p = trader.position
    if p and not p.get("virtual") and p.get("bid"):
        total += (p["bid"] - p["buy"]) * p["qty"]
    return round(total, 2)


def retired_pnl(running: set, since: date) -> float:
    """Lo ganado o perdido desde esa fecha por bots creados que ya no están en marcha: también cuenta para la cuenta."""
    from . import custom_bots as CB
    from . import config
    from .store import Store
    total = 0.0
    for b in CB.load_all(include_archived=True):
        if b["id"] not in running and (config.DATA_DIR / f"{b['id']}.db").exists():
            total += realized(Store(b["id"]), b["name"], since)
    return round(total, 2)


# ============================================================================= periodos en los que ya saltó un límite

def trips(store, meta: str = "risk_trips") -> dict:
    try:
        d = json.loads(store.get_meta(meta) or "{}")
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def set_trip(store, kind: str, day: date, limit: float, meta: str = "risk_trips") -> None:
    store.set_meta(meta, json.dumps({**trips(store, meta), kind: {"key": period_key(day, kind), "limit": limit}}))


def is_tripped(store, kind: str, day: date, limit: float, meta: str = "risk_trips") -> bool:
    """El del día vale hasta el final del día. El de la semana o el mes se levanta antes si subes o quitas el límite."""
    t = trips(store, meta).get(kind)
    if not isinstance(t, dict) or t.get("key") != period_key(day, kind):
        return False
    return True if kind == "day" else bool(limit) and limit <= float(t.get("limit") or 0)


def clean_limit(v) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        x = math.nan
    if isinstance(v, bool) or not math.isfinite(x) or x < 0:
        raise ValueError("El límite tiene que ser un número igual o mayor que 0 (0 = sin límite). No se ha cambiado.")
    return round(min(1e7, x), 2)


# ============================================================================= apuestas repetidas

_CORR: dict = {}


def correlation(a: str, b: str, day: date, loader=None) -> float | None:
    """Cuánto se parecen dos mercados (cambio diario de los últimos 60 días). Sin datos: None (o 1 si son el mismo)."""
    if a == b:
        return 1.0
    key = (*sorted((a, b)), day)
    if key in _CORR:
        return _CORR[key]
    try:
        if loader is None:
            from .market import daily as loader
        x, y = loader(a), loader(b)
        days = sorted(d for d in set(x) & set(y) if d < day)[-61:]
        ra = [x[d][3] / x[p][3] - 1 for p, d in zip(days, days[1:])]
        rb = [y[d][3] / y[p][3] - 1 for p, d in zip(days, days[1:])]
        c = _pearson(ra, rb) if len(ra) >= 30 else None
    except Exception as e:  # noqa: BLE001
        log.warning("Parecido entre %s y %s no disponible: %s", a, b, e)
        c = None
    if len(_CORR) > 500:
        _CORR.clear()
    _CORR[key] = c
    return c


def _pearson(a: list[float], b: list[float]) -> float | None:
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    sa, sb = sum((x - ma) ** 2 for x in a), sum((y - mb) ** 2 for y in b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(sa * sb) if sa and sb else None


def same_bet(trader, side: str, others, day: date, corr=correlation) -> str | None:
    """¿Otro bot ya tiene una apuesta que gana y pierde con esta? Devuelve un texto que lo explica, o None."""
    for t in others:
        p = t.position
        if t is trader or not p or p.get("virtual"):
            continue
        c = corr(trader.und, t.und, day)
        if c is None or abs(c) < CORR_MIN:
            continue
        if (p["side"] == side) == (c > 0):
            how = "el mismo mercado" if t.und == trader.und else f"{t.und} y {trader.und} se mueven casi igual"
            return f"{t.name} ya tiene {p['etf']} y es la misma apuesta ({how})"
    return None


# ============================================================================= reparto del dinero

def allocate(bots: list[dict], total: float, method: str) -> dict[str, float]:
    """bots = [{"mode", "vol"}]. "igual": a partes iguales. "riesgo": más dinero al que menos se mueve (1 / volatilidad).
    Cada bot recibe al menos 10 $ y la suma es exactamente el total."""
    if not bots:
        return {}
    if not math.isfinite(total) or total < 10 * len(bots):
        raise ValueError(f"Hacen falta al menos ${10 * len(bots)} para repartir entre {len(bots)} bots (10 $ cada uno).")
    if method not in ("igual", "riesgo"):
        raise ValueError("Reparto no válido.")
    vols = [b.get("vol") for b in bots]
    if method == "riesgo" and any(not v or v <= 0 for v in vols):
        raise ValueError("Faltan velas diarias de algún mercado: todavía no se puede repartir por riesgo.")
    w = [1.0] * len(bots) if method == "igual" else [1 / v for v in vols]
    out = [0.0] * len(bots)
    free, left = set(range(len(bots))), total
    while free:  # los que se quedarían por debajo de 10 $ reciben 10 $ y el resto se reparte otra vez
        s = sum(w[i] for i in free)
        low = {i for i in free if left * w[i] / s < 10}
        if not low:
            for i in free:
                out[i] = left * w[i] / s
            break
        for i in low:
            out[i] = 10.0
        left -= 10.0 * len(low)
        free -= low
    cents = [int(x * 100) for x in out]
    for i in sorted(range(len(out)), key=lambda i: out[i] * 100 - cents[i], reverse=True)[:max(0, round(total * 100) - sum(cents))]:
        cents[i] += 1
    return {b["mode"]: c / 100 for b, c in zip(bots, cents)}


# ============================================================================= bots que se alejan de su simulación

DRIFT_DAYS = 10
DRIFT_MIN = 5


def drift(store, day: date, capital: float) -> dict | None:
    """Diferencia acumulada entre lo real y lo simulado en los últimos días con informe y alguna operación. None si aún
    hay menos de 5 días así (con menos es ruido)."""
    rows = []
    for d in store.days()[::-1]:
        if d > day.isoformat():
            continue
        raw = store.get_meta(f"livecheck_{d}")
        r = json.loads(raw) if raw else None
        if r and not r.get("error") and (r["live"]["n"] or r["sim"]["n"]):
            rows.append(r)
        if len(rows) >= DRIFT_DAYS:
            break
    if len(rows) < DRIFT_MIN or capital <= 0:
        return None
    live, sim = sum(r["live"]["pnl"] for r in rows), sum(r["sim"]["pnl"] for r in rows)
    return {"days": len(rows), "live": round(live, 2), "sim": round(sim, 2), "diff": round(live - sim, 2),
            "pct": round((live - sim) / capital, 4), "different_days": sum(not r["same_trades"] for r in rows if r["live"]["n"] or r["sim"]["n"])}
