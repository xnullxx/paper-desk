"""Datos de mercado para los bots y la simulación: velas de 1 min por día (Day), caché en disco
(qqqbots_data/minute_cache, feed SIP de Alpaca), calendario oficial (cierres anticipados a las 13:00) e historia
reciente para el bot en vivo (fetch_bars)."""
from __future__ import annotations

import logging
import pickle
from collections import defaultdict
from datetime import date, datetime, timedelta

from . import config

log = logging.getLogger("qqqbots")

CACHE = config.DATA_DIR / "minute_cache"


# ============================================================================= datos

class Day:
    """Velas de 1 min de un día, por minuto desde las 9:30 (None si en ese minuto no hubo operaciones)."""
    __slots__ = ("d", "n", "o", "h", "l", "c", "v", "_mv")  # _mv: caché de movimientos desde la apertura

    def __init__(self, d: date, n: int):
        self.d, self.n = d, n
        self.o = [None] * n
        self.h = [None] * n
        self.l = [None] * n
        self.c = [None] * n
        self.v = [0.0] * n

    def close_at(self, k: int) -> float | None:
        """Último precio conocido hasta el minuto k (incluido)."""
        while k >= 0:
            if self.c[k] is not None:
                return self.c[k]
            k -= 1
        return None

    @property
    def open(self) -> float | None:
        return next((x for x in self.o if x is not None), None)

    @property
    def last(self) -> float | None:
        return self.close_at(self.n - 1)


def _fetch_year(sym: str, year: int, until: date) -> dict[date, Day]:
    from alpaca.data.enums import Adjustment, DataFeed
    from alpaca.data.historical.stock import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame

    client = StockHistoricalDataClient(config.ALPACA_API_KEY, config.ALPACA_SECRET_KEY)
    start = datetime(year, 1, 1, tzinfo=config.ET)
    end = min(datetime(year + 1, 1, 1, tzinfo=config.ET),
              datetime.combine(until + timedelta(days=1), datetime.min.time(), config.ET),
              datetime.now(config.ET) - timedelta(minutes=16))  # el plan gratuito no da SIP de los últimos 15 min
    raw = client.get_stock_bars(StockBarsRequest(symbol_or_symbols=sym, timeframe=TimeFrame.Minute, start=start,
                                                 end=end, feed=DataFeed.SIP, adjustment=Adjustment.RAW)).data.get(sym, [])
    by_day: dict[date, list] = defaultdict(list)
    for b in raw:
        t = b.timestamp.astimezone(config.ET)
        k = (t.hour - 9) * 60 + t.minute - 30
        if 0 <= k < 390:
            by_day[t.date()].append((k, float(b.open), float(b.high), float(b.low), float(b.close), float(b.volume)))
    out = {}
    for d, rows in by_day.items():
        day = Day(d, 390)
        for k, o, h, lo, c, v in rows:
            day.o[k], day.h[k], day.l[k], day.c[k], day.v[k] = o, h, lo, c, v
        out[d] = day
    return out


def load(sym: str, start: date, end: date) -> dict[date, Day]:
    """Velas de 1 min de `sym` entre dos fechas, con caché por año en qqqbots_data/minute_cache."""
    CACHE.mkdir(exist_ok=True)
    out: dict[date, Day] = {}
    today = datetime.now(config.ET).date()
    for year in range(start.year, end.year + 1):
        f = CACHE / f"{sym}_{year}.pkl"
        data = None
        if f.exists():
            data = pickle.loads(f.read_bytes())
            if year == today.year and max(data, default=date.min) < min(end, today - timedelta(days=1)):
                data = None  # año en curso incompleto: se vuelve a descargar
        if data is None:
            log.info("Descargando velas de 1 min de %s (%d)...", sym, year)
            data = _fetch_year(sym, year, min(end, today))
            f.write_bytes(pickle.dumps(data, protocol=pickle.HIGHEST_PROTOCOL))
        out.update({d: x for d, x in data.items() if start <= d <= end})
    return out


def market_calendar(start: date, end: date) -> dict[date, int]:
    """Minutos de sesión de cada día según el calendario oficial de Alpaca (390, o 210 si cierra a las 13:00).
    Se guarda en qqqbots_data/calendar.json; sin conexión devuelve {} y se usa la estimación por las velas."""
    import json

    f = config.DATA_DIR / "calendar.json"
    cal = {date.fromisoformat(k): v for k, v in json.loads(f.read_text())} if f.exists() else {}
    cal = dict(cal) if isinstance(cal, dict) else {}
    if not cal or min(cal) > start or max(cal) < min(end, datetime.now(config.ET).date() - timedelta(days=1)):
        try:
            from alpaca.trading.client import TradingClient
            from alpaca.trading.requests import GetCalendarRequest

            tc = TradingClient(config.ALPACA_API_KEY, config.ALPACA_SECRET_KEY, paper=True)
            for c in tc.get_calendar(GetCalendarRequest(start=min(start, date(2016, 1, 1)), end=max(end, date(2027, 12, 31)))):
                o, cl = c.open, c.close
                cal[c.date] = (cl.hour * 60 + cl.minute) - (o.hour * 60 + o.minute)
            f.write_text(json.dumps([[d.isoformat(), v] for d, v in sorted(cal.items())]))
        except Exception as e:  # noqa: BLE001
            log.warning("Calendario de Alpaca no disponible (%s); estimo los cierres anticipados por las velas", e)
    return cal


def session_lengths(qqq: dict[date, Day], cal: dict[date, int] | None = None) -> None:
    """Minutos reales de cada sesión: 210 en los días de cierre anticipado (13:00). Sin calendario, se estima:
    ojo, en esos días el feed trae operaciones fuera de hora hasta las 16:00 que no cuentan."""
    if cal is None and qqq:
        cal = market_calendar(min(qqq), max(qqq))
    for d, day in qqq.items():
        if cal and d in cal:
            day.n = min(390, cal[d])
        else:
            last = max((k for k in range(390) if day.c[k] is not None), default=389)
            day.n = 210 if last < 240 else 390


def fetch_bars(symbols: list[str], start: date, end: date) -> dict[str, list]:
    """Velas de 1 min (Bar) de la sesión normal entre dos fechas. SIP si el plan lo permite (no da los últimos
    15 min), si no IEX. Para la historia que necesita el bot en vivo al empezar el día."""
    from alpaca.data.enums import DataFeed
    from alpaca.data.historical.stock import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame

    from .indicators import Bar

    client = StockHistoricalDataClient(config.ALPACA_API_KEY, config.ALPACA_SECRET_KEY)
    a = datetime.combine(start, datetime.min.time(), config.ET)
    b = min(datetime.combine(end + timedelta(days=1), datetime.min.time(), config.ET),
            datetime.now(config.ET) - timedelta(minutes=16))
    data = {}
    for feed in (DataFeed.SIP, DataFeed.IEX):
        try:
            data = client.get_stock_bars(StockBarsRequest(symbol_or_symbols=symbols, timeframe=TimeFrame.Minute,
                                                          start=a, end=b, feed=feed)).data
            break
        except Exception as e:  # noqa: BLE001
            log.warning("Velas %s no disponibles (%s); pruebo otro feed", feed, e)
    out: dict[str, list] = {}
    for sym in symbols:
        bars = []
        for x in data.get(sym, []):
            t = x.timestamp.astimezone(config.ET)
            if 9 * 60 + 30 <= t.hour * 60 + t.minute < 16 * 60:
                bars.append(Bar(t, float(x.open), float(x.high), float(x.low), float(x.close), float(x.volume)))
        out[sym] = bars
    return out
