"""Calendario de eventos para no operar ciertos días: resultados de empresas, datos de inflación (IPC) y de empleo.

- Resultados: fechas de Yahoo Finance (yfinance). Si la empresa publica después del cierre, el día que reacciona el
  mercado es la sesión siguiente; si publica antes de la apertura, ese mismo día.
- IPC y empleo: fechas de publicación oficiales de FRED (Reserva Federal de St. Louis), con una clave gratuita de FRED
  (Ajustes → Conexiones). Incluyen las fechas futuras ya programadas.

Todo se guarda en qqqbots_data/events.json y se actualiza solo cada semana (o desde el panel).
"""
from __future__ import annotations

import json
import logging
import time
from datetime import date, datetime, timedelta

from . import config

log = logging.getLogger("qqqbots")
FRED_RELEASES = {"cpi": 10, "nfp": 50}  # FRED release_id: 10 = Consumer Price Index, 50 = Employment Situation
_CACHE: dict = {"mtime": None, "data": None}


def _file():
    return config.DATA_DIR / "events.json"


def load() -> dict:
    f = _file()
    try:
        mt = f.stat().st_mtime
    except FileNotFoundError:
        return {"earnings": {}, "cpi": [], "nfp": [], "updated": {}}
    if _CACHE["mtime"] != mt or _CACHE.get("path") != str(f):
        _CACHE.update(mtime=mt, path=str(f), data=json.loads(f.read_text(encoding="utf-8")))
    return _CACHE["data"]


def _save(d: dict) -> None:
    import os
    f = _file()
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)
    _CACHE["mtime"] = None


def is_event(kind: str, day: date, sym: str | None = None) -> bool:
    d = load()
    if kind == "earnings":
        return day.isoformat() in set(d.get("earnings", {}).get(sym or "", []))
    return day.isoformat() in set(d.get(kind, []))


def _trading_days() -> list[date]:
    from .noise import market_calendar
    return sorted(market_calendar(date(2015, 1, 1), date(2027, 12, 31)))


def reaction_day(ts: datetime, days: list[date]) -> date:
    """Sesión en la que el mercado reacciona a unos resultados publicados en `ts` (hora de Nueva York)."""
    import bisect
    t = ts.astimezone(config.ET)
    d = t.date()
    after = t.hour * 60 + t.minute >= 16 * 60  # después del cierre: reacciona la sesión siguiente
    i = bisect.bisect_right(days, d) if after else bisect.bisect_left(days, d)
    return days[i] if i < len(days) else d + timedelta(days=1 if after else 0)


def refresh_earnings(syms: list[str], fetch=None) -> dict:
    """fetch(sym) -> lista de datetime con hora. Por defecto yfinance (Yahoo)."""
    def default_fetch(sym):
        import yfinance as yf
        df = yf.Ticker(sym).get_earnings_dates(limit=60)
        return [x.to_pydatetime() for x in df.index] if df is not None else []

    fetch = fetch or default_fetch
    days = _trading_days()
    d = load()
    d.setdefault("earnings", {})
    out = {}
    for sym in syms:
        try:
            stamps = fetch(sym)
            d["earnings"][sym] = sorted({reaction_day(ts, days).isoformat() for ts in stamps})
            out[sym] = len(d["earnings"][sym])
        except Exception as e:  # noqa: BLE001
            log.warning("Resultados de %s no disponibles: %s", sym, e)
            out[sym] = None
    d.setdefault("updated", {})["earnings"] = datetime.now(config.ET).isoformat(timespec="seconds")
    _save(d)
    return out


def refresh_macro(api_key: str, get=None) -> dict:
    """Fechas de publicación del IPC y del informe de empleo desde FRED. get(url, params) -> dict JSON."""
    def default_get(url, params):
        import requests
        r = requests.get(url, params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    get = get or default_get
    d = load()
    out = {}
    for kind, rid in FRED_RELEASES.items():
        js = get("https://api.stlouisfed.org/fred/release/dates",
                 {"release_id": rid, "api_key": api_key, "file_type": "json", "limit": 10000, "sort_order": "asc",
                  "include_release_dates_with_no_data": "true", "realtime_start": "2015-01-01", "realtime_end": "9999-12-31"})
        dates = sorted({x["date"] for x in js.get("release_dates", []) if x.get("date", "") >= "2015-01-01"})
        d[kind] = dates
        out[kind] = len(dates)
    d.setdefault("updated", {})["macro"] = datetime.now(config.ET).isoformat(timespec="seconds")
    _save(d)
    return out


def check_fred_key(api_key: str, get=None) -> bool:
    def default_get(url, params):
        import requests
        r = requests.get(url, params=params, timeout=20)
        return r.json() if r.status_code == 200 else {}
    get = get or default_get
    js = get("https://api.stlouisfed.org/fred/release", {"release_id": 10, "api_key": api_key, "file_type": "json"})
    return bool(js.get("releases"))


def stock_syms() -> list[str]:
    from .custom_rules import UNDERLYINGS
    return [k for k, v in UNDERLYINGS.items() if v.get("group") == "Acciones"]


def refresh_all(force: bool = False) -> dict:
    """Actualiza lo que haga falta (cada 7 días, o ya si force)."""
    d = load()
    up = d.get("updated", {})
    out = {}

    def stale(k):
        try:
            return force or (time.time() - datetime.fromisoformat(up[k]).timestamp()) > 7 * 86400
        except (KeyError, ValueError):
            return True

    syms = stock_syms()
    if stale("earnings") or set(syms) - set(d.get("earnings", {})):  # también si falta alguna acción nueva
        out["earnings"] = refresh_earnings(syms)
    if config.FRED_API_KEY and stale("macro"):
        try:
            out["macro"] = refresh_macro(config.FRED_API_KEY)
        except Exception as e:  # noqa: BLE001
            log.warning("Calendario de FRED no disponible: %s", e)
            out["macro"] = {"error": str(e)[:120]}
    return out


def keep_fresh(every_s: float = 6 * 3600, sleep=time.sleep, rounds: int | None = None) -> None:
    """Para el programa en marcha: mira cada 6 h si toca actualizar (refresh_all solo descarga si han pasado 7 días)."""
    n = 0
    while rounds is None or n < rounds:
        try:
            refresh_all()
        except Exception as e:  # noqa: BLE001  sin internet, etc.: se vuelve a probar en la siguiente vuelta
            log.warning("Calendario de eventos no actualizado: %s", e)
        n += 1
        sleep(every_s)


def summary() -> dict:
    d = load()
    return {"earnings": {k: len(v) for k, v in d.get("earnings", {}).items()}, "cpi": len(d.get("cpi", [])),
            "nfp": len(d.get("nfp", [])), "updated": d.get("updated", {})}
