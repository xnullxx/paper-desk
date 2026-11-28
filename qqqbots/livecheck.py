"""Informe diario "real frente a simulado": cada día, después del cierre, se repite la sesión con la simulación (mismas
reglas, mismo capital, costes realistas) y se compara con lo que hizo el bot de verdad: operaciones, precios de
entrada, deslizamiento y resultado. Si la simulación se parece a la realidad, sus resultados de años son creíbles."""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timedelta

log = logging.getLogger("qqqbots")


def _hhmm(day: date, k: int, delay: int = 1) -> str:
    t = datetime.combine(day, time(9, 30)) + timedelta(minutes=k + 1 + delay - 1)
    return t.strftime("%H:%M")


def simulate_day(trader, day: date, fetch=None) -> dict:
    """Repite `day` con las reglas del bot. `fetch(symbols, start, end)` -> {sym: [Bar]} (por defecto Alpaca)."""
    from . import custom_rules as CR
    from . import noise_rules as R
    from .costs import Costs
    from .noise import fetch_bars
    from .noise_live import days_from_bars

    fetch = fetch or fetch_bars
    cfg = trader.cfg
    bull, bear = trader.etfs
    need = max(cfg.lookback, getattr(cfg, "trend_ma", 0), getattr(cfg, "vol_days", 0) + 1, 20)
    try:
        hist = [d for d in trader.load_history(day, int(need * 1.6) + 15) if d.d < day]
    except TypeError:
        hist = [d for d in trader.load_history(day) if d.d < day]
    syms = [s for s in (trader.und, bull, bear) if s]
    bars = fetch(syms, day, day)
    today = {s: next((d for d in days_from_bars(bars.get(s, [])) if d.d == day), None) for s in syms}
    if not today.get(trader.und):
        raise RuntimeError("no hay velas de hoy del índice")
    und = {d.d: d for d in hist}
    und[day] = today[trader.und]
    etf = {s: ({day: today[s]} if today.get(s) else {}) for s in (bull, bear) if s}
    capital = trader.capital or trader.equity()
    if getattr(trader, "bot_id", None):  # bot creado
        rules = trader.rules
        dd = CR.daily_data(rules) if any(CR.daily_needs(rules)) else None
        return CR.simulate(und, etf, rules, day, day, capital=capital, compound=False, costs=Costs("realista"), daily=dd)
    return R.simulate(und, etf, bull, bear, day, day, cfg, capital=capital, compound=False, costs=Costs("realista"))


def compare(trader, day: date, sim: dict) -> dict:
    live = [t for t in trader.store.trades(day.isoformat(), day.isoformat()) if t["bot"] == trader.name and t["status"] == "closed"]
    stt = sim["trades"]
    pairs, slips = [], []
    for i in range(max(len(live), len(stt))):
        a = live[i] if i < len(live) else None
        b = stt[i] if i < len(stt) else None
        row = {"live": None, "sim": None}
        if a:
            row["live"] = {"time": a["buy_time"][11:16], "etf": a["contract"], "buy": a["buy_price"], "sell": a["sell_price"],
                           "out": (a["sell_time"] or "")[11:16], "pnl": round(a["pnl"] or 0, 2), "reason": a["exit_reason"]}
        if b:
            row["sim"] = {"time": _hhmm(day, b["k"]), "etf": b["etf"], "buy": b["buy"], "sell": b["sell"],
                          "out": _hhmm(day, b["exit_k"]), "pnl": round(b["pnl"], 2), "reason": b["reason"]}
        if a and b and a["contract"] == b["etf"] and b["buy"]:
            slips.append(a["buy_price"] / b["buy"] - 1)
        pairs.append(row)
    lp, sp = round(sum(t["pnl"] or 0 for t in live), 2), round(sum(t["pnl"] for t in stt), 2)
    same_trades = len(live) == len(stt) and all(r["live"] and r["sim"] and r["live"]["etf"] == r["sim"]["etf"] for r in pairs)
    if not live and not stt:
        note = "Ni el bot ni la simulación operaron: coinciden."
    elif same_trades:
        note = (f"Mismas operaciones. Diferencia de resultado {lp - sp:+.2f} $"
                + (f"; entrada real {sum(slips) / len(slips) * 100:+.2f} % frente a la simulada." if slips else "."))
    else:
        note = (f"Operaciones distintas: el bot hizo {len(live)} y la simulación {len(stt)}. Puede ser por el retraso de los "
                "datos en vivo, una cotización que no entró o un reinicio a media sesión.")
    return {"day": day.isoformat(), "bot": trader.name, "live": {"n": len(live), "pnl": lp}, "sim": {"n": len(stt), "pnl": sp},
            "diff": round(lp - sp, 2), "same_trades": same_trades,
            "avg_entry_slip_pct": round(sum(slips) / len(slips), 5) if slips else None, "pairs": pairs, "note": note,
            "at": datetime.now().isoformat(timespec="seconds")}


def run(trader, day: date, fetch=None) -> dict:
    """Simula el día, lo compara y lo guarda en la base del bot (meta "livecheck_AAAA-MM-DD")."""
    try:
        res = compare(trader, day, simulate_day(trader, day, fetch))
    except Exception as e:  # noqa: BLE001
        log.warning("%s: informe real frente a simulado no disponible: %s", trader.name, e)
        res = {"day": day.isoformat(), "bot": trader.name, "error": str(e)[:200]}
    trader.store.set_meta(f"livecheck_{day.isoformat()}", json.dumps(res))
    return res
