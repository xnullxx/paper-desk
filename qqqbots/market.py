"""Contexto diario del mercado para las reglas y la simulación: velas diarias ajustadas, volatilidad, medias de
varios días, calendario de reuniones de la Fed y comparación con "comprar y mantener".

Las velas de 1 minuto (noise.py) vienen sin ajustar; para lo que mira varios días atrás se usan velas diarias
ajustadas por splits y dividendos (qqqbots_data/daily_cache), reescaladas al precio sin ajustar del día anterior
para poder compararlas con el precio de hoy.
"""
from __future__ import annotations

import bisect
import json
import logging
import math
import pickle
import time as _time
from datetime import date, datetime, timedelta
from pathlib import Path

from . import config

log = logging.getLogger("qqqbots")
DAILY = config.DATA_DIR / "daily_cache"
_MEM: dict = {}


# ============================================================================= velas diarias

def daily(sym: str, max_age_h: float = 12.0) -> dict[date, tuple]:
    """{fecha: (apertura, máximo, mínimo, cierre, volumen)} diarias ajustadas desde 2015. Caché en disco (se renueva
    cada `max_age_h` horas) y en memoria. Sin conexión devuelve lo que haya en disco (o {})."""
    hit = _MEM.get(sym)
    if hit and _time.time() - hit[0] < 600:
        return hit[1]
    DAILY.mkdir(parents=True, exist_ok=True)
    f = DAILY / f"{config.file_sym(sym)}.pkl"
    data = pickle.loads(f.read_bytes()) if f.exists() else None
    if data is None or _time.time() - f.stat().st_mtime > max_age_h * 3600:
        try:
            data = _fetch_daily(sym)
            from .noise import _write_atomic
            _write_atomic(f, pickle.dumps(data, protocol=pickle.HIGHEST_PROTOCOL))
        except Exception as e:  # noqa: BLE001
            log.warning("Velas diarias de %s no disponibles (%s)", sym, e)
            data = data or {}
    _MEM[sym] = (_time.time(), data)
    return data


def _fetch_daily(sym: str) -> dict[date, tuple]:
    from alpaca.data.enums import Adjustment, DataFeed
    from alpaca.data.historical.stock import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame

    end = datetime.now(config.ET) - timedelta(minutes=16)
    if config.is_crypto(sym):  # velas diarias de 24 h (día UTC)
        from .noise import crypto_bars
        raw = crypto_bars(sym, TimeFrame.Day, datetime(2015, 1, 1, tzinfo=config.ET), end).get(sym, [])
        return {b.timestamp.date(): (float(b.open), float(b.high), float(b.low), float(b.close), float(b.volume))
                for b in raw}
    client = StockHistoricalDataClient(config.ALPACA_API_KEY, config.ALPACA_SECRET_KEY)
    raw = []
    for feed in (DataFeed.SIP, DataFeed.IEX):
        try:
            raw = client.get_stock_bars(StockBarsRequest(symbol_or_symbols=sym, timeframe=TimeFrame.Day,
                                                         start=datetime(2015, 1, 1, tzinfo=config.ET), end=end,
                                                         feed=feed, adjustment=Adjustment.ALL)).data.get(sym, [])
            break
        except Exception as e:  # noqa: BLE001
            log.warning("Velas diarias %s (%s) no disponibles: %s", sym, feed, e)
    return {b.timestamp.astimezone(config.ET).date(): (float(b.open), float(b.high), float(b.low), float(b.close),
                                                         float(b.volume)) for b in raw}


class DailySeries:
    """Velas diarias ordenadas con acceso rápido a "los N días anteriores a la fecha d"."""

    def __init__(self, bars: dict[date, tuple]):
        self.dates = sorted(bars)
        self.o = [bars[d][0] for d in self.dates]
        self.h = [bars[d][1] for d in self.dates]
        self.l = [bars[d][2] for d in self.dates]
        self.c = [bars[d][3] for d in self.dates]

    def __bool__(self):
        return bool(self.dates)

    def before(self, d: date) -> int:
        """Cuántos días hay estrictamente antes de d (índice del primer día >= d)."""
        return bisect.bisect_left(self.dates, d)

    def window(self, d: date, n: int) -> slice | None:
        i = self.before(d)
        return slice(i - n, i) if i >= n else None

    def last_close(self, d: date) -> float | None:
        i = self.before(d)
        return self.c[i - 1] if i else None


def realized_vol(closes: list[float], n: int) -> float | None:
    """Volatilidad anualizada (fracción: 0,25 = 25 %) de los últimos n rendimientos diarios. Ignora saltos de más
    del 25 % en un día (splits sin ajustar en las velas de 1 minuto)."""
    rets = []
    for a, b in zip(closes[-n - 1:-1], closes[-n:]):
        if a and b:
            r = math.log(b / a)
            if abs(r) < 0.25:
                rets.append(r)
    if len(rets) < max(3, n // 2):
        return None
    m = sum(rets) / len(rets)
    var = sum((r - m) ** 2 for r in rets) / max(1, len(rets) - 1)
    return math.sqrt(var) * math.sqrt(252)


def vol_fraction(size_pct: float, vol_target: float, leverage: int, closes: list[float], n: int) -> float:
    """Parte del capital a usar: con objetivo de volatilidad, la que hace que la posición (con su apalancamiento) se
    mueva como `vol_target` anual; nunca más de `size_pct`. Sin datos, `size_pct`."""
    if not vol_target:
        return size_pct
    v = realized_vol(closes, n)
    if not v:
        return size_pct
    return max(0.0, min(size_pct, vol_target / (leverage * v)))


# ============================================================================= días de evento

_FOMC: set | None = None


def fomc_days() -> set[date]:
    global _FOMC
    if _FOMC is None:
        f = Path(__file__).parent / "data" / "fomc.json"
        _FOMC = {date.fromisoformat(x) for x in json.loads(f.read_text(encoding="utf-8"))["dates"]}
    return _FOMC


# ============================================================================= comprobar con "comprar y mantener"

def buy_and_hold(sym: str, start: date, end: date, capital: float, bars: dict | None = None) -> dict | None:
    """Comprar `sym` con todo el capital al abrir el primer día y venderlo al cierre del último (precios ajustados,
    con dividendos). Para comparar una estrategia con no hacer nada."""
    s = DailySeries(bars if bars is not None else daily(sym))
    days = [i for i, d in enumerate(s.dates) if start <= d <= end]
    if len(days) < 2:
        return None
    o0 = s.o[days[0]]
    curve, peak, dd = [], capital, 0.0
    rets, prev = [], o0
    for i in days:
        val = capital * s.c[i] / o0
        curve.append({"day": s.dates[i].isoformat(), "capital": round(val, 2)})
        peak = max(peak, val)
        dd = min(dd, val / peak - 1)
        rets.append(s.c[i] / prev - 1)
        prev = s.c[i]
    final = curve[-1]["capital"]
    m = sum(rets) / len(rets)
    sd = math.sqrt(sum((r - m) ** 2 for r in rets) / max(1, len(rets) - 1))
    return {"sym": sym, "final": final, "pct": round(final / capital - 1, 4), "max_dd_pct": round(dd, 4),
            "sharpe": round(m / sd * math.sqrt(252), 2) if sd else None, "curve": curve}
