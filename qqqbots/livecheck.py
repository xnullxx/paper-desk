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
        if rules["protect"].get("overnight"):
            raise RuntimeError("mantiene operaciones de un día para otro: no se puede comparar día a día")
        dd = CR.daily_data(rules) if any(CR.daily_needs(rules)) else None
        return CR.simulate(und, etf, rules, day, day, capital=capital, compound=False, costs=Costs("realista"), daily=dd)
    return R.simulate(und, etf, bull, bear, day, day, cfg, capital=capital, compound=False, costs=Costs("realista"))


SKIPS = [("desk paused", "el bot estaba en pausa"), ("not filled", "la orden no entró: el precio se movió antes"), ("no quote", "no había cotización en ese momento"),
         ("order error", "Alpaca rechazó la orden"), ("entries closed", "estaba demasiado cerca del cierre"), ("already in a trade", "ya tenía otra operación"),
         ("no history", "le faltaban días de historia"), ("blocked: capital", "su capital no llegaba a la orden mínima"), ("loss limit", "había saltado un límite de pérdida"),
         ("account limit", "se habría pasado del dinero máximo invertido"), ("inside zone", "con los precios en directo estaba dentro de su zona"),
         ("idle", "con los precios en directo no se cumplían las reglas"), ("waiting for pullback", "esperaba un retroceso que no llegó"),
         ("limit order", "la orden límite no llegó a entrar")]


def explain(trader, day: date, row: dict, decisions: list[dict]) -> str:
    """Una frase con el porqué más probable de que una operación real y la simulada no coincidan."""
    a, b = row["live"], row["sim"]
    if a and b:
        if a["etf"] != b["etf"]:
            return f"El bot compró {a['etf']} y la simulación {b['etf']}: a esa hora el precio en directo y el histórico cayeron en lados distintos."
        slip = a["buy"] / b["buy"] - 1 if b["buy"] else 0.0
        parts = []
        if abs(slip) >= 0.0005:
            parts.append(f"entró un {abs(slip) * 100:.2f} % más {'caro' if slip > 0 else 'barato'}")
        if a["reason"] != b["reason"]:
            from .telegram import REASONS
            parts.append(f"salió por {REASONS.get(a['reason'], a['reason'])} y la simulación por {REASONS.get(b['reason'], b['reason'])}")
        elif b["sell"] and abs(a["sell"] / b["sell"] - 1) >= 0.0005:
            s = a["sell"] / b["sell"] - 1
            parts.append(f"vendió un {abs(s) * 100:.2f} % {'más caro' if s > 0 else 'más barato'}")
        return "Misma operación: " + (" y ".join(parts) if parts else "precios casi iguales") + "."
    if b:  # la simulación operó y el bot no: ¿qué decidió en ese momento?
        near = [d for d in decisions if abs(_minutes(d["ts"][11:16]) - _minutes(b["time"])) <= 2]
        for d in near:
            why = next((t for k, t in SKIPS if k in (d["action"] or "")), None)
            if why:
                return f"La simulación compró {b['etf']} a las {b['time']} y el bot no: {why}."
            if (d["action"] or "").startswith("skipped: "):
                return f"La simulación compró {b['etf']} a las {b['time']} y el bot no: {d['action'][9:]}."
        if not near:
            return f"La simulación compró {b['etf']} a las {b['time']} y el bot no tiene ninguna decisión apuntada a esa hora: el programa no estaba en marcha o no le llegaron velas."
        return f"La simulación compró {b['etf']} a las {b['time']} y el bot no."
    if a["reason"] == "Manual close":
        return f"El bot compró {a['etf']} a las {a['time']} y lo cerraste a mano."
    return f"El bot compró {a['etf']} a las {a['time']} y la simulación no: el precio en directo de ese minuto no es idéntico al histórico."


def _minutes(hhmm: str) -> int:
    try:
        return int(hhmm[:2]) * 60 + int(hhmm[3:5])
    except ValueError:
        return -999


def telegram_text(r: dict) -> str:
    import html
    line = (f"<b>{html.escape(r['bot'])}</b>: real {r['live']['pnl']:+.2f} $ ({r['live']['n']} op.) · "
            f"simulado {r['sim']['pnl']:+.2f} $ ({r['sim']['n']} op.)")
    why = [p["why"] for p in r["pairs"] if p.get("why") and not p["why"].endswith("precios casi iguales.")]
    return line + "".join(f"\n   {html.escape(w)}" for w in why[:3])


def compare(trader, day: date, sim: dict) -> dict:
    live = [t for t in trader.store.trades(day.isoformat(), day.isoformat()) if t["bot"] == trader.name and t["status"] == "closed"]
    live, stt, pairs0 = _pair(live, sim["trades"], day)
    try:
        decisions = [d for d in trader.store.signal_log(day.isoformat(), day.isoformat()) if d["bot"] == trader.name]
    except Exception:  # noqa: BLE001
        decisions = []
    pairs, slips = [], []
    for a, b in pairs0:
        row = {"live": None, "sim": None}
        if a:
            row["live"] = {"time": a["buy_time"][11:16], "etf": a["contract"], "buy": a["buy_price"], "sell": a["sell_price"],
                           "out": (a["sell_time"] or "")[11:16], "pnl": round(a["pnl"] or 0, 2), "reason": a["exit_reason"]}
        if b:
            row["sim"] = {"time": _hhmm(day, b["k"]), "etf": b["etf"], "buy": b["buy"], "sell": b["sell"],
                          "out": _hhmm(day, b["exit_k"]), "pnl": round(b["pnl"], 2), "reason": b["reason"]}
        if a and b and a["contract"] == b["etf"] and b["buy"]:
            slips.append(a["buy_price"] / b["buy"] - 1)
        row["why"] = explain(trader, day, row, decisions)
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


def _pair(live: list[dict], sim: list[dict], day: date) -> tuple[list, list, list]:
    """Empareja cada operación real con la simulada del mismo ETF que empezó más cerca (a 20 min como mucho); las que no
    tienen pareja quedan solas. Así una operación de más no descoloca a todas las demás."""
    left, out = list(range(len(sim))), []
    for t in live:
        m = _minutes((t["buy_time"] or "")[11:16])
        near = sorted((abs(_minutes(_hhmm(day, sim[i]["k"])) - m), sim[i]["etf"] != t["contract"], i) for i in left)
        near = [x for x in near if x[0] <= 20]
        best = min(near, key=lambda x: (x[1], x[0]))[2] if near else None
        if best is not None:
            left.remove(best)
        out.append((t, sim[best] if best is not None else None))
    out += [(None, sim[i]) for i in left]
    when = lambda p: _minutes((p[0]["buy_time"] or "")[11:16]) if p[0] else _minutes(_hhmm(day, p[1]["k"]))  # noqa: E731
    return live, sim, sorted(out, key=when)


def run(trader, day: date, fetch=None) -> dict:
    """Simula el día, lo compara y lo guarda en la base del bot (meta "livecheck_AAAA-MM-DD")."""
    try:
        res = compare(trader, day, simulate_day(trader, day, fetch))
    except Exception as e:  # noqa: BLE001
        log.warning("%s: informe real frente a simulado no disponible: %s", trader.name, e)
        res = {"day": day.isoformat(), "bot": trader.name, "error": str(e)[:200]}
    trader.store.set_meta(f"livecheck_{day.isoformat()}", json.dumps(res))
    return res
