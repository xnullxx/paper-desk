"""Panel → Ajustes → Funcionamiento y riesgo, e informe "real frente a simulado".

    GET  /api/v2/ops                 límites de la cuenta, resultado de hoy, arranque automático, supervisor
    POST /api/v2/risk                {max_daily_loss, max_exposure, server_stops}
    POST /api/v2/autostart           {on: true|false}
    GET  /api/v2/livecheck/{mode}    informe del último día (o ?day=AAAA-MM-DD)
"""
from __future__ import annotations

import json
from datetime import date, datetime

from fastapi import Body, FastAPI, HTTPException

from . import config


def register(app: FastAPI, st) -> None:
    from .engine import risk_settings, save_risk

    def bot_modes() -> list[str]:
        from . import custom_bots as CB
        from .noise_live import SPECS
        return list(SPECS) + [b["id"] for b in CB.load_all() if b.get("active")]

    @app.get("/api/v2/ops")
    def ops():
        from .supervisor import autostart
        system = st("system")
        today = datetime.now(config.ET).date().isoformat()
        from . import limits
        from .web import bot_name
        day = date.fromisoformat(today)
        pnl, invested, periods = 0.0, 0.0, {k: 0.0 for k in limits.PERIODS}
        for m in bot_modes():
            s = st(m)
            if s.get_desk().signals_only:
                continue  # las operaciones de "solo avisar" no son dinero
            for k in limits.PERIODS:
                periods[k] += limits.realized(s, bot_name(m), limits.period_start(day, k))
            for v in s.statuses().values():
                p = (v or {}).get("position")
                if p:
                    for k in limits.PERIODS:
                        periods[k] += p.get("unreal") or 0
                    invested += (p.get("bid") or p.get("entry") or 0) * (p.get("qty") or 0)
        for k in limits.PERIODS:
            periods[k] += limits.retired_pnl(set(bot_modes()), limits.period_start(day, k))
        pnl = periods["day"]
        risk = risk_settings(system)
        health = json.loads(system.get_meta("health") or "null") or {}
        from . import __version__
        from .backup import list_backups
        bks = list_backups()
        from .engine import ACCOUNT_LIMITS
        return {"risk": risk, "today_pnl": round(pnl, 2), "pnl": {k: round(v, 2) for k, v in periods.items()}, "invested": round(invested, 2),
                "tripped": system.get_meta("risk_tripped") == today,
                "tripped_periods": [k for k in limits.PERIODS if limits.is_tripped(system, k, day, risk[ACCOUNT_LIMITS[k]])], "autostart": autostart("status"),
                "supervised": bool(health.get("supervised")), "version": __version__,
                "backups": {"n": len(bks), "last": bks[0] if bks else None}}

    @app.get("/api/v2/version")
    def version():
        from . import __version__
        return {"version": __version__, "demo": config.DEMO}

    @app.get("/api/v2/logs")
    def logs(lines: int = 200):
        from .logs import tail
        return {"lines": tail(lines)}

    @app.post("/api/v2/backup")
    def backup_now():
        from .backup import backup_all
        try:
            return backup_all()
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, f"No se pudo hacer la copia: {str(e)[:150]}") from None

    @app.post("/api/v2/risk")
    def set_risk(body: dict = Body(...)):
        system = st("system")
        try:
            new = save_risk(system, body)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        system.event("system", "cmd", f"límites de la cuenta cambiados desde el panel: {new}")
        return new

    @app.post("/api/v2/autostart")
    def set_autostart(body: dict = Body(...)):
        from .supervisor import autostart
        r = autostart("on" if body.get("on") else "off")
        if r.get("error"):
            raise HTTPException(400, r["error"])
        return r

    @app.get("/api/v2/livecheck/{mode}")
    def livecheck(mode: str, day: str | None = None):
        s = st(mode)
        if day:
            raw = s.get_meta(f"livecheck_{day}")
        else:
            days = [d for d in s.days()][::-1][:10]
            raw = next((s.get_meta(f"livecheck_{d}") for d in days if s.get_meta(f"livecheck_{d}")), None)
        return json.loads(raw) if raw else None
