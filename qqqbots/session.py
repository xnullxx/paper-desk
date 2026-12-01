"""La sesión regular (9:30–16:00 de Nueva York, o 9:30–13:00 los días de cierre anticipado), pase lo que pase.

La bolsa de EE. UU. amplía su horario (Nasdaq y otras, 23 horas al día y 5 días, previsto desde el 6/12/2026). Las
reglas, las simulaciones y los costes de Paper Desk son de la sesión regular, así que los bots solo operan en ella:
aunque Alpaca diga "abierto" de noche, aquí cuenta como cerrado, y el cierre es siempre el de la sesión regular.
Al revés no se fuerza nada: si Alpaca dice "cerrado" (festivo inesperado, parada), está cerrado.
"""
from __future__ import annotations

import logging
import time as _time
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from . import config

log = logging.getLogger("qqqbots")
OPEN = time(9, 30)
FULL = 390  # minutos de una sesión completa


@dataclass
class RegularClock:
    """Lo que usa el motor del reloj de Alpaca, limitado a la sesión regular."""
    is_open: bool
    next_open: datetime
    next_close: datetime
    outside: bool = False  # Alpaca dice abierto, pero fuera de la sesión regular


def bounds(day: date, cal: dict[date, int]) -> tuple[datetime, datetime] | None:
    """(apertura, cierre) de la sesión regular de ese día, o None si no hay. Sin calendario: de lunes a viernes."""
    n = cal.get(day) if cal else (FULL if day.weekday() < 5 else None)
    if not n or n <= 0:
        return None
    a = datetime.combine(day, OPEN, config.ET)
    return a, a + timedelta(minutes=min(FULL, n))


def regular(clock, cal: dict[date, int], now: datetime | None = None) -> RegularClock:
    """El reloj de Alpaca limitado a la sesión regular. `cal` = noise.market_calendar (minutos de sesión por día)."""
    now = (now or getattr(clock, "timestamp", None) or datetime.now(config.ET)).astimezone(config.ET)
    today = bounds(now.date(), cal)
    inside = bool(today and today[0] <= now < today[1])
    is_open = bool(clock.is_open) and inside
    broker_open, broker_close = clock.next_open.astimezone(config.ET), clock.next_close.astimezone(config.ET)
    nxt = None
    for i in range(0, 15):
        b = bounds(now.date() + timedelta(days=i), cal)
        if b and b[0] > now:
            nxt = b
            break
    # Alpaca cerrado y con la próxima apertura más tarde (cierre extraordinario): se le hace caso
    if nxt and not clock.is_open and broker_open.time() == OPEN and broker_open > nxt[0]:
        nxt = bounds(broker_open.date(), cal) or (broker_open, broker_open + timedelta(minutes=FULL))
    if nxt is None:
        nxt = (broker_open, broker_close)
    if is_open:  # el cierre más temprano de los dos (por si Alpaca cierra antes de lo previsto)
        close = min(today[1], broker_close) if broker_close > now else today[1]
    else:
        close = nxt[1]
    return RegularClock(is_open, nxt[0], close, outside=bool(clock.is_open) and not inside)


class Sessions:
    """Calendario del motor: se lee una vez al día (y se reintenta si falla)."""

    def __init__(self, fetch=None):
        self.fetch, self.day, self.cal, self.told, self.tried = fetch, None, {}, None, None

    def calendar(self, today: date, mono=None) -> dict[date, int]:
        mono = _time.monotonic() if mono is None else mono
        if self.day != today and (self.tried is None or mono - self.tried >= 600):  # si falla, reintenta a los 10 min
            self.tried = mono
            try:
                if self.fetch is None:
                    from .noise import market_calendar
                    self.fetch = market_calendar
                cal = self.fetch(today, today + timedelta(days=15))
                # solo vale si llega más allá de hoy: si no, un calendario viejo haría pasar hoy por festivo
                self.cal = cal if cal and max(cal) > today else {}
                self.day = today if self.cal else None
            except Exception as e:  # noqa: BLE001
                log.warning("Calendario del mercado no disponible (%s): uso lunes a viernes, 9:30–16:00", e)
                self.cal = {}
        return self.cal

    def clock(self, raw, now: datetime | None = None) -> RegularClock:
        t = (now or getattr(raw, "timestamp", None) or datetime.now(config.ET)).astimezone(config.ET)
        c = regular(raw, self.calendar(t.date()), t)
        if c.outside and self.told != t.date():
            self.told = t.date()
            log.info("Alpaca tiene el mercado abierto fuera de la sesión regular: los bots esperan a las 9:30")
        return c


def daily_mismatch(sym: str, day: date, minutes: int = FULL, bars=None, daily=None, tol: float = 0.005) -> str | None:
    """¿La vela diaria de Alpaca sigue siendo la de la sesión regular? Devuelve el aviso, o None si coincide o faltan
    datos. `bars(sym, day)` -> [(minuto, máximo, mínimo)] ; `daily(sym, day)` -> (máximo, mínimo)."""
    rows = [(h, lo) for k, h, lo in (bars or _bars)(sym, day) if 0 <= k < min(FULL, minutes)]
    d = (daily or _daily)(sym, day)
    if len(rows) < 100 or not d:
        return None
    hi, lo = max(h for h, _ in rows), min(x for _, x in rows)
    if abs(d[0] / hi - 1) <= tol and abs(d[1] / lo - 1) <= tol:
        return None
    return (f"La vela diaria de {sym} ({d[1]:.2f}–{d[0]:.2f}) no coincide con la sesión de 9:30 a 16:00 "
            f"({lo:.2f}–{hi:.2f}). Los bots con reglas de días anteriores pueden decidir distinto que en la simulación.")


def _bars(sym: str, day: date) -> list:
    from .noise import fetch_bars
    return [((b.t.hour - 9) * 60 + b.t.minute - 30, b.h, b.l) for b in fetch_bars([sym], day, day)[sym]]


def _daily(sym: str, day: date):
    from alpaca.data.enums import Adjustment, DataFeed
    from alpaca.data.historical.stock import StockHistoricalDataClient
    from alpaca.data.requests import StockBarsRequest
    from alpaca.data.timeframe import TimeFrame

    a = datetime.combine(day, time(0, 0), config.ET)
    raw = StockHistoricalDataClient(config.ALPACA_API_KEY, config.ALPACA_SECRET_KEY).get_stock_bars(StockBarsRequest(
        symbol_or_symbols=sym, timeframe=TimeFrame.Day, start=a,
        end=min(a + timedelta(days=1), datetime.now(config.ET) - timedelta(minutes=16)), feed=DataFeed.SIP,
        adjustment=Adjustment.RAW)).data.get(sym, [])
    x = next((b for b in raw if b.timestamp.astimezone(config.ET).date() == day), None)
    return (float(x.high), float(x.low)) if x else None
