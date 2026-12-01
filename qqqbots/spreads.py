"""Horquillas de verdad: se miden con las cotizaciones históricas de Alpaca (SIP, gratis con 15 min de retraso) en varias
horas de los últimos días y se guardan en qqqbots_data/spreads.json. Las usa el modelo de costes "medido"."""
from __future__ import annotations

import json
import logging
import os
import threading
import time as _time
from datetime import date, datetime, time, timedelta

from . import config

log = logging.getLogger("qqqbots")
DAYS = 5                 # sesiones que se miran
MAX_AGE = 30             # días que vale una medición
WINDOW_S = 40            # segundos de cotizaciones por muestra
# tramo de la sesión -> horas a las que se toma la muestra (las de después del cierre, en días cortos, se saltan)
SAMPLES = {"open": [(9, 31), (9, 33)], "early": [(9, 38), (9, 42)], "mid": [(10, 30), (12, 0), (14, 0), (15, 30)], "late": [(15, 52), (15, 57)]}
_LOCK = threading.Lock()
_MEM: dict = {"mtime": None, "data": {}}


def _path():
    return config.DATA_DIR / "spreads.json"


def bucket(k: int, n: int) -> str:
    """Tramo del minuto k de una sesión de n minutos (los mismos cortes que el modelo realista)."""
    return "open" if k < 5 else "early" if k < 15 else "late" if n - k <= 10 else "mid"


def load() -> dict:
    p = _path()
    try:
        mt = p.stat().st_mtime
        if _MEM["mtime"] != (str(p), mt):
            x = json.loads(p.read_text(encoding="utf-8"))
            _MEM.update(mtime=(str(p), mt), data=x if isinstance(x, dict) else {})
        return _MEM["data"]
    except (OSError, ValueError):
        return {}


def fresh(sym: str, today: date | None = None) -> bool:
    e = load().get(sym)
    if not e:
        return False
    try:
        return ((today or datetime.now(config.ET).date()) - date.fromisoformat(e["at"])).days <= MAX_AGE
    except (KeyError, TypeError, ValueError):
        return False


def half_bps(sym: str, k: int, n: int) -> float | None:
    """Media horquilla medida (puntos básicos) para ese minuto, o None si no se ha medido ese símbolo."""
    e = load().get(sym)
    if not e:
        return None
    b = e.get("bps") or {}
    return b.get(bucket(k, n)) or b.get("mid")


def _fetch(sym: str, start: datetime, end: datetime) -> list[tuple[float, float, float]]:
    """[(segundo, bid, ask)] de las cotizaciones SIP entre dos momentos."""
    from alpaca.data.enums import DataFeed
    from alpaca.data.historical.stock import StockHistoricalDataClient
    from alpaca.data.requests import StockQuotesRequest
    c = StockHistoricalDataClient(config.ALPACA_API_KEY, config.ALPACA_SECRET_KEY)
    q = c.get_stock_quotes(StockQuotesRequest(symbol_or_symbols=sym, start=start, end=end, limit=2000, feed=DataFeed.SIP)).data.get(sym, [])
    return [(x.timestamp.timestamp(), float(x.bid_price or 0), float(x.ask_price or 0)) for x in q]


def sample_bps(rows: list[tuple[float, float, float]]) -> float | None:
    """Media horquilla (pb) ponderada por lo que duró cada cotización. Las absurdas (cruzadas, de más del 5 %) no cuentan."""
    tot = w = 0.0
    for a, b in zip(rows, rows[1:] + rows[-1:]):
        t, bid, ask = a
        if bid <= 0 or ask < bid:
            continue
        sp = (ask - bid) / ((ask + bid) / 2)
        if sp > 0.05:
            continue
        d = max(b[0] - t, 1e-6)
        tot, w = tot + sp / 2 * 1e4 * d, w + d
    return tot / w if w else None


def measure(sym: str, sessions: dict[date, int] | None = None, fetch=None, pause: float = 0.35, now: datetime | None = None) -> dict | None:
    """Mide `sym` y lo guarda. None si no hay cotizaciones (cripto, demo, sin conexión…)."""
    if config.is_crypto(sym) or (config.DEMO and fetch is None):
        return None
    fetch = fetch or _fetch
    now = now or datetime.now(config.ET)
    if sessions is None:
        from .noise import market_calendar
        a = now.date() - timedelta(days=14)
        sessions = {d: m for d, m in market_calendar(a, now.date()).items() if a <= d < now.date()}
    got: dict[str, list[float]] = {k: [] for k in SAMPLES}
    used = sorted(sessions)[-DAYS:]
    for d in used:
        close = datetime.combine(d, time(9, 30), config.ET) + timedelta(minutes=sessions[d])
        for b, hours in SAMPLES.items():
            for h, m in hours:
                t = datetime.combine(d, time(h, m), config.ET)
                if b == "late":  # los últimos minutos de esa sesión, aunque cierre antes
                    t = close - timedelta(minutes=960 - h * 60 - m)
                elif t + timedelta(seconds=WINDOW_S) > close:
                    continue
                try:
                    v = sample_bps(fetch(sym, t, t + timedelta(seconds=WINDOW_S)))
                except Exception as e:  # noqa: BLE001
                    log.warning("Cotizaciones de %s no disponibles: %s", sym, e)
                    v = None
                if v is not None:
                    got[b].append(v)
                if pause:
                    _time.sleep(pause)
    if not got["mid"]:
        return None
    med = lambda xs: round(sorted(xs)[len(xs) // 2], 3)  # noqa: E731
    e = {"at": now.date().isoformat(), "days": len(used), "n": sum(len(x) for x in got.values()), "bps": {b: med(x) for b, x in got.items() if x}}
    with _LOCK:
        data = {**load(), sym: e}
        tmp = _path().with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, _path())
    return e


def ensure(symbols, fetch=None) -> dict[str, dict | None]:
    """Mide lo que falte o esté viejo de esos símbolos (a la vez, uno por hilo). Devuelve lo que hay de cada uno."""
    todo = [s for s in dict.fromkeys(x for x in symbols if x) if not fresh(s)]
    th = [threading.Thread(target=measure, args=(s,), kwargs={"fetch": fetch}, daemon=True) for s in todo]
    for t in th:
        t.start()
    for t in th:
        t.join(120)
    return {s: load().get(s) for s in symbols if s}
