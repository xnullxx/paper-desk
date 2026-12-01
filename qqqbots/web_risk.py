"""Ajustes → Riesgo: reparto del dinero entre los bots. Historial → Día a día: lo que hizo cada bot y lo que se esperaba.

    GET  /api/v2/allocation?total=&method=igual|riesgo    propuesta (no cambia nada)
    POST /api/v2/allocation                               {rows: [{mode, amount}]}: cambia el capital inicial de cada bot
    GET  /api/v2/daily?day=AAAA-MM-DD                     resumen de un día (sin día: el último que haya)
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime

from fastapi import Body, FastAPI, HTTPException

from . import config, limits


def register(app: FastAPI, st) -> None:
    def bots_now() -> list[dict]:
        """Bots en marcha, con su dinero actual (solo el de verdad) y lo que se mueve su ETF al año."""
        from . import custom_bots as CB
        from .noise_live import SPECS
        from .web_noise import bot_meta
        out = []
        for m in [*SPECS, *(b["id"] for b in CB.load_all() if b.get("active"))]:
            s = st(m)
            meta, ds = bot_meta(s, m), s.get_desk()
            name = meta["spec"]["name"]
            done = limits.realized(s, name) if ds.compound else 0.0
            busy = bool(s.open_trades()) or any((v or {}).get("position") for v in s.statuses().values())
            lev = meta["cfg"].get("leverage") if meta["kind"] == "noise" else meta["bot"]["rules"].get("leverage")
            out.append({"mode": m, "name": name, "und": meta["spec"]["und"], "now": round(ds.capital + done, 2), "start": ds.capital,
                        "earned": done, "busy": busy, "signals_only": ds.signals_only, "vol": _vol(meta["spec"]["und"], lev or 1)})
        return out

    def _vol(und: str, lev: float) -> float | None:
        try:
            from .market import daily
            x = daily(und)
            days = sorted(x)[-61:]
            r = [x[b][3] / x[a][3] - 1 for a, b in zip(days, days[1:])]
            if len(r) < 30:
                return None
            mean = sum(r) / len(r)
            return round(math.sqrt(sum((v - mean) ** 2 for v in r) / (len(r) - 1)) * math.sqrt(252) * lev, 4)
        except Exception:  # noqa: BLE001
            return None

    @app.get("/api/v2/allocation")
    def allocation(total: float | None = None, method: str = "igual"):
        bots = [b for b in bots_now() if not b["signals_only"]]
        tot = total if total is not None else round(sum(b["now"] for b in bots), 2)
        error, want = None, {}
        try:
            want = limits.allocate(bots, tot, method)
        except ValueError as e:
            error = str(e)
        day = datetime.now(config.ET).date()
        pairs = []
        for i, a in enumerate(bots):
            for b in bots[i + 1:]:
                c = limits.correlation(a["und"], b["und"], day)
                if c is not None:
                    pairs.append({"a": a["name"], "b": b["name"], "corr": round(c, 2), "same": abs(c) >= limits.CORR_MIN})
        return {"bots": [{**b, "amount": want.get(b["mode"])} for b in bots], "total": tot, "method": method, "error": error,
                "pairs": pairs, "busy": any(b["busy"] for b in bots)}

    @app.post("/api/v2/allocation")
    def apply(body: dict = Body(...)):
        from .web import check_capital
        rows = body.get("rows")
        known = {b["mode"]: b for b in bots_now() if not b["signals_only"]}
        if not isinstance(rows, list) or not rows or any(not isinstance(r, dict) or r.get("mode") not in known for r in rows):
            raise HTTPException(400, "El reparto no es válido.")
        if len({r["mode"] for r in rows}) != len(rows):
            raise HTTPException(400, "Hay un bot repetido en el reparto.")
        plan = []
        for r in rows:  # primero se comprueba todo; si algo falla no se cambia ninguno
            b = known[r["mode"]]
            if b["busy"]:
                raise HTTPException(409, f"{b['name']} tiene una operación abierta: espera a que se cierre para repartir.")
            amount = check_capital(r.get("amount"))
            start = round(amount - b["earned"], 2)  # el capital inicial al que, sumando lo ya ganado, sale esa cantidad
            if not 10 <= start <= 1_000_000:
                raise HTTPException(400, f"{b['name']}: con lo que lleva ganado o perdido no puede quedarse en ${amount:,.2f}.")
            plan.append((b, start, amount))
        for b, start, amount in plan:
            st(b["mode"]).update_desk({"capital": start})
            st(b["mode"]).event("desk", "cmd", f"reparto del dinero: ahora opera con ${amount:,.2f}")
        return {"ok": True, "n": len(plan)}

    @app.get("/api/v2/daily")
    def daily(day: str | None = None):
        from .web_product import _modes
        by: dict[str, dict] = {}
        for m in _modes(st):
            s = st(m)
            for k, v in s.conn().execute("SELECT k, v FROM meta WHERE k LIKE 'livecheck_2%'"):
                by.setdefault(k[10:], {})[m] = v
        days = sorted(by)
        if day:
            try:
                day = date.fromisoformat(day).isoformat()
            except ValueError:
                raise HTTPException(400, "Fecha no válida (usa AAAA-MM-DD).") from None
        day = day or (days[-1] if days else None)
        rows = []
        for m, raw in by.get(day, {}).items():
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            rows.append({"mode": m, **r})
        ok = [r for r in rows if not r.get("error")]
        return {"day": day, "days": days[-250:], "bots": rows, "live": round(sum(r["live"]["pnl"] for r in ok), 2),
                "sim": round(sum(r["sim"]["pnl"] for r in ok), 2)}
