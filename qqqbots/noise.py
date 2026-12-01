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


def crypto_bars(symbols, timeframe, start: datetime, end: datetime | None) -> dict:
    """Velas de cripto de Alpaca (gratis, 24 h): {símbolo: [velas]}."""
    from alpaca.data.historical.crypto import CryptoHistoricalDataClient
    from alpaca.data.requests import CryptoBarsRequest

    client = CryptoHistoricalDataClient(config.ALPACA_API_KEY or None, config.ALPACA_SECRET_KEY or None)
    return client.get_crypto_bars(CryptoBarsRequest(symbol_or_symbols=symbols, timeframe=timeframe, start=start,
                                                    end=end)).data


def _fetch_year(sym: str, year: int, until: date) -> dict[date, Day]:
    from alpaca.data.enums import Adjustment, DataFeed
    from alpaca.data.historical.stock import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame

    start = datetime(year, 1, 1, tzinfo=config.ET)
    end = min(datetime(year + 1, 1, 1, tzinfo=config.ET),
              datetime.combine(until + timedelta(days=1), datetime.min.time(), config.ET),
              datetime.now(config.ET) - timedelta(minutes=16))  # el plan gratuito no da SIP de los últimos 15 min
    if config.is_crypto(sym):
        raw = crypto_bars(sym, TimeFrame.Minute, start, end).get(sym, [])
    else:
        client = StockHistoricalDataClient(config.ALPACA_API_KEY, config.ALPACA_SECRET_KEY)
        raw = client.get_stock_bars(StockBarsRequest(symbol_or_symbols=sym, timeframe=TimeFrame.Minute, start=start,
                                                     end=end, feed=DataFeed.SIP, adjustment=Adjustment.RAW)).data.get(sym, [])
    cal = market_calendar(start.date(), end.date()) if config.is_crypto(sym) else None
    by_day: dict[date, list] = defaultdict(list)
    for b in raw:
        t = b.timestamp.astimezone(config.ET)
        k = (t.hour - 9) * 60 + t.minute - 30
        if 0 <= k < 390:
            by_day[t.date()].append((k, float(b.open), float(b.high), float(b.low), float(b.close), float(b.volume)))
    out = {}
    for d, rows in by_day.items():
        if cal and d not in cal:
            continue  # cripto: solo los días que abre la bolsa
        day = Day(d, 390)
        for k, o, h, lo, c, v in rows:
            day.o[k], day.h[k], day.l[k], day.c[k], day.v[k] = o, h, lo, c, v
        out[d] = day
    return out


_LOCKS: dict = {}
_LOCKS_GUARD = __import__("threading").Lock()


def _file_lock(f):
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(str(f), __import__("threading").Lock())


def _write_atomic(f, data: bytes) -> None:
    """Escribe a un temporal y lo cambia de nombre: quien lea nunca ve un archivo a medias."""
    import os
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, f)


def load(sym: str, start: date, end: date) -> dict[date, Day]:
    """Velas de 1 min de `sym` entre dos fechas, con caché por año en qqqbots_data/minute_cache."""
    CACHE.mkdir(exist_ok=True)
    out: dict[date, Day] = {}
    today = datetime.now(config.ET).date()
    for year in range(start.year, end.year + 1):
        f = CACHE / f"{config.file_sym(sym)}_{year}.pkl"
        with _file_lock(f):  # dos simulaciones a la vez no descargan ni escriben el mismo año dos veces
            data = None
            if f.exists():
                data = pickle.loads(f.read_bytes())
                if year == today.year and max(data, default=date.min) < min(end, today - timedelta(days=1)):
                    data = None  # año en curso incompleto: se vuelve a descargar
            if data is None:
                log.info("Descargando velas de 1 min de %s (%d)...", sym, year)
                data = _fetch_year(sym, year, min(end, today))
                _write_atomic(f, pickle.dumps(data, protocol=pickle.HIGHEST_PROTOCOL))
        out.update({d: x for d, x in data.items() if start <= d <= end})
    return out


# ============================================================================= pre-apertura (4:00–9:15)
# Hasta las 9:15 y no hasta las 9:30: con el plan gratuito los datos SIP llegan con 15 min de retraso, así el bot en vivo
# tiene a las 9:31 exactamente lo mismo que usa la simulación.
PRE_START, PRE_END = 4 * 60, 9 * 60 + 15
_PRE_MEM: dict = {}  # (sym, año) -> (cuándo, datos)


def _fetch_pre(sym: str, start: datetime, end: datetime) -> dict[date, tuple]:
    """{fecha: (máximo, mínimo, último, volumen)} de la pre-apertura, con velas de 5 min SIP sin ajustar."""
    from alpaca.data.enums import Adjustment, DataFeed
    from alpaca.data.historical.stock import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

    client = StockHistoricalDataClient(config.ALPACA_API_KEY, config.ALPACA_SECRET_KEY)
    end = min(end, datetime.now(config.ET) - timedelta(minutes=16))
    if end <= start:
        return {}
    raw = client.get_stock_bars(StockBarsRequest(symbol_or_symbols=sym, timeframe=TimeFrame(5, TimeFrameUnit.Minute),
                                                 start=start, end=end, feed=DataFeed.SIP,
                                                 adjustment=Adjustment.RAW)).data.get(sym, [])
    return pre_summary((b.timestamp, float(b.high), float(b.low), float(b.close), float(b.volume)) for b in raw)


def pre_summary(rows) -> dict[date, tuple]:
    """(hora, máximo, mínimo, cierre, volumen) ordenadas -> resumen de la pre-apertura de cada día."""
    agg: dict = {}
    for ts, h, lo, c, v in rows:
        t = ts.astimezone(config.ET)
        m = t.hour * 60 + t.minute
        if not (PRE_START <= m and m + 5 <= PRE_END):
            continue
        a = agg.get(t.date())
        if a is None:
            agg[t.date()] = [h, lo, c, v]
        else:
            a[0], a[1], a[2], a[3] = max(a[0], h), min(a[1], lo), c, a[3] + v
    return {d: tuple(a) for d, a in agg.items()}


def load_pre_year(sym: str, year: int, fetch=None) -> dict[date, tuple]:
    import time as _t
    fetch = fetch or _fetch_pre
    key = (sym, year)
    hit = _PRE_MEM.get(key)
    today = datetime.now(config.ET).date()
    if hit and (year < today.year or _t.time() - hit[0] < 6 * 3600):
        return hit[1]
    CACHE.mkdir(exist_ok=True)
    f = CACHE / f"{config.file_sym(sym)}_{year}_pre.pkl"
    with _file_lock(f):
        data = pickle.loads(f.read_bytes()) if f.exists() else None
        if data is not None and year == today.year and max(data, default=date.min) < today - timedelta(days=1) \
                and _t.time() - f.stat().st_mtime > 12 * 3600:
            data = None  # año en curso: se vuelve a descargar (como mucho dos veces al día)
        if data is None:
            log.info("Descargando la pre-apertura de %s (%d)...", sym, year)
            try:
                data = fetch(sym, datetime(year, 1, 1, tzinfo=config.ET),
                             min(datetime(year + 1, 1, 1, tzinfo=config.ET), datetime.combine(today, datetime.min.time(), config.ET)))
                _write_atomic(f, pickle.dumps(data, protocol=pickle.HIGHEST_PROTOCOL))
            except Exception as e:  # noqa: BLE001
                log.warning("Pre-apertura de %s (%d) no disponible: %s", sym, year, e)
                data = pickle.loads(f.read_bytes()) if f.exists() else {}
    _PRE_MEM[key] = (_t.time(), data)
    return data


class PreMarket:
    """Pre-apertura de un símbolo día a día. Los días pasados salen de la caché por años; el de hoy se pide a las 9:31
    (cuando ya hay datos hasta las 9:15). `data` = {fecha: (máx, mín, último, volumen)} fijo (pruebas)."""

    def __init__(self, sym: str, data: dict | None = None, fetch=None):
        self.sym, self.data, self.fetch = sym, data, fetch or _fetch_pre
        self._today: tuple = (None, 0.0, None)  # (día, último intento, datos)

    def _year(self, y: int) -> dict:
        return self.data if self.data is not None else load_pre_year(self.sym, y, self.fetch)

    def get(self, d: date):
        now = datetime.now(config.ET)
        if self.data is None and d == now.date():
            return self._live(d, now)
        return self._year(d.year).get(d)

    def _live(self, d: date, now: datetime):
        import time as _t
        day, at, x = self._today
        if day == d and x:
            return x
        if now.hour * 60 + now.minute < 9 * 60 + 31 or (day == d and _t.time() - at < 60):
            return None
        try:
            x = self.fetch(self.sym, datetime.combine(d, datetime.min.time(), config.ET),
                           datetime.combine(d, datetime.min.time(), config.ET) + timedelta(minutes=PRE_END)).get(d)
        except Exception as e:  # noqa: BLE001
            log.warning("Pre-apertura de hoy de %s no disponible: %s", self.sym, e)
            x = None
        self._today = (d, _t.time(), x)
        return x

    def prev_vols(self, d: date, n: int = 20) -> list[float]:
        """Volumen de la pre-apertura de los `n` días anteriores a d que tengan datos."""
        rows = {**self._year(d.year - 1), **self._year(d.year)} if self.data is None else self.data
        return [rows[x][3] for x in sorted((x for x in rows if x < d), reverse=True)[:n]]


_PRE_OBJ: dict = {}


def premarket(sym: str) -> PreMarket:
    if sym not in _PRE_OBJ:
        _PRE_OBJ[sym] = PreMarket(sym, data={} if config.is_crypto(sym) else None)  # la cripto no tiene pre-apertura
    return _PRE_OBJ[sym]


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
                o, cl = c.open, c.close  # solo la sesión regular, aunque el calendario traiga algún día la ampliada
                cal[c.date] = max(0, min(960, cl.hour * 60 + cl.minute) - max(570, o.hour * 60 + o.minute))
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

    a = datetime.combine(start, datetime.min.time(), config.ET)
    b = min(datetime.combine(end + timedelta(days=1), datetime.min.time(), config.ET),
            datetime.now(config.ET) - timedelta(minutes=16))
    data = {}
    stocks = [s for s in symbols if not config.is_crypto(s)]
    coins = [s for s in symbols if config.is_crypto(s)]
    if stocks:
        client = StockHistoricalDataClient(config.ALPACA_API_KEY, config.ALPACA_SECRET_KEY)
        for feed in (DataFeed.SIP, DataFeed.IEX):
            try:
                data = dict(client.get_stock_bars(StockBarsRequest(symbol_or_symbols=stocks, timeframe=TimeFrame.Minute,
                                                                   start=a, end=b, feed=feed)).data)
                break
            except Exception as e:  # noqa: BLE001
                log.warning("Velas %s no disponibles (%s); pruebo otro feed", feed, e)
    if coins:
        try:
            data.update(crypto_bars(coins, TimeFrame.Minute, a, b))
        except Exception as e:  # noqa: BLE001
            log.warning("Velas de cripto no disponibles: %s", e)
    cal = market_calendar(start, end) if coins else {}
    out: dict[str, list] = {}
    for sym in symbols:
        bars = []
        for x in data.get(sym, []):
            t = x.timestamp.astimezone(config.ET)
            if config.is_crypto(sym) and cal and t.date() not in cal:
                continue  # cripto: solo los días que abre la bolsa
            if 9 * 60 + 30 <= t.hour * 60 + t.minute < 16 * 60:
                bars.append(Bar(t, float(x.open), float(x.high), float(x.low), float(x.close), float(x.volume)))
        out[sym] = bars
    return out
