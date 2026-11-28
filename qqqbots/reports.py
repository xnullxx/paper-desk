"""Informes semanales y mensuales: resultado de cada bot en la semana (o el mes), operaciones, ganadoras, mejor y peor
operación. Se envían solos por Telegram (y correo/Discord si están conectados) al cierre de la última sesión de la
semana o del mes; también se pueden ver o enviar desde el panel."""
from __future__ import annotations

import html
import json
from datetime import date, timedelta

from . import config

DEFAULTS = {"weekly": True, "monthly": True}
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre"]


def settings(system) -> dict:
    try:
        return {**DEFAULTS, **json.loads(system.get_meta("reports") or "{}")}
    except ValueError:
        return dict(DEFAULTS)


def save_settings(system, patch: dict) -> dict:
    s = settings(system)
    for k in DEFAULTS:
        if k in patch:
            s[k] = bool(patch[k])
    system.set_meta("reports", json.dumps(s))
    return s


def period(kind: str, day: date) -> tuple[date, date, str]:
    """(primer día, último día, nombre) de la semana (lunes a domingo) o del mes de `day`."""
    if kind == "week":
        a = day - timedelta(days=day.weekday())
        b = a + timedelta(days=6)
        return a, b, f"semana del {a.day}/{a.month} al {(b - timedelta(days=2)).day}/{(b - timedelta(days=2)).month}"
    a = day.replace(day=1)
    b = (a + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return a, b, f"{MONTHS[a.month - 1]} de {a.year}"


def is_last_session(kind: str, day: date, sessions) -> bool:
    """¿Es `day` la última sesión de su semana o mes? `sessions` = fechas con bolsa abierta (calendario)."""
    nxt = min((d for d in sessions if d > day), default=None)
    if nxt is None:  # sin calendario: viernes / último día laborable del mes
        nxt = day + timedelta(days=3 if day.weekday() == 4 else 1)
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
    if kind == "week":
        return nxt.isocalendar()[:2] != day.isocalendar()[:2]
    return (nxt.year, nxt.month) != (day.year, day.month)


def build(kind: str, day: date, bots: list[tuple[str, object]]) -> dict:
    """bots = [(nombre, base)]. Solo operaciones reales cerradas (las de "solo avisar" se cuentan aparte)."""
    a, b, name = period(kind, day)
    rows, total = [], 0.0
    for bname, store in bots:
        tr = [t for t in store.trades(a.isoformat(), b.isoformat()) if t["bot"] == bname and t["status"] == "closed"]
        real = [t for t in tr if t.get("kind") != "virtual"]
        pnls = [t["pnl"] or 0.0 for t in real]
        pnl = round(sum(pnls), 2)
        total += pnl
        ds = store.get_desk()
        rows.append({"bot": bname, "n": len(real), "pnl": pnl, "wins": sum(1 for p in pnls if p > 0),
                     "best": max(pnls) if pnls else None, "worst": min(pnls) if pnls else None,
                     "virtual": len(tr) - len(real), "capital": ds.capital,
                     "pct": pnl / ds.capital if ds.capital else None})
    return {"kind": kind, "from": a.isoformat(), "to": b.isoformat(), "name": name, "bots": rows,
            "total": round(total, 2), "n": sum(r["n"] for r in rows)}


def text(rep: dict) -> str:
    from .telegram import money
    title = "Informe semanal" if rep["kind"] == "week" else "Informe mensual"
    lines = [f"📅 <b>{title}</b> · {html.escape(rep['name'])}"]
    for r in rep["bots"]:
        if not r["n"] and not r["virtual"]:
            lines.append(f"\n<b>{html.escape(r['bot'])}</b>: sin operaciones")
            continue
        line = f"\n<b>{html.escape(r['bot'])}</b>: <b>{money(r['pnl'])}</b>"
        if r["pct"] is not None:
            line += f" ({r['pct'] * 100:+.1f} % del capital)"
        if r["n"]:
            line += (f"\n   {r['n']} operaciones · {round(r['wins'] / r['n'] * 100)} % ganadoras · "
                     f"mejor {money(r['best'])} · peor {money(r['worst'])}")
        if r["virtual"]:
            line += f"\n   {r['virtual']} señales en modo solo avisar (sin dinero)"
        lines.append(line)
    lines.append(f"\n<b>Total: {money(rep['total'])}</b> en {rep['n']} operaciones")
    return "\n".join(lines)


def maybe_send(system, tg, bots: list, day: date, sessions=None) -> list[str]:
    """Al cierre: envía los informes que tocan hoy (una sola vez cada uno). Devuelve cuáles envió."""
    if sessions is None:
        from .noise import market_calendar
        try:
            sessions = sorted(market_calendar(day, day + timedelta(days=40)))
        except Exception:  # noqa: BLE001
            sessions = []
    cfg, sent = settings(system), []
    for kind, flag in (("week", "weekly"), ("month", "monthly")):
        if not cfg[flag] or not is_last_session(kind, day, sessions):
            continue
        a, _, _ = period(kind, day)
        key = f"report_{kind}_{a.isoformat()}"
        if system.get_meta(key):
            continue
        system.set_meta(key, day.isoformat())
        tg.send(text(build(kind, day, bots)))
        sent.append(kind)
    return sent


def today() -> date:
    from datetime import datetime
    return datetime.now(config.ET).date()
