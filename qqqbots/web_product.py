"""Rutas del panel para el diario de operaciones, los informes, los avisos por Discord/correo y el acceso desde el móvil."""
from __future__ import annotations

from fastapi import Body, FastAPI, HTTPException, Request

from . import config
from .notify_en import out


def _modes(st) -> list[str]:
    from . import custom_bots as CB
    from .noise_live import SPECS
    return list(SPECS) + [b["id"] for b in CB.load_all() if not b.get("archived")]


def _bots(st) -> list[tuple[str, object]]:
    from .web import bot_name
    return [(bot_name(m), st(m)) for m in _modes(st)]


def journal(st, tag: str | None = None, limit: int = 300) -> dict:
    from .web import bot_name
    rows = []
    for m in _modes(st):
        name = bot_name(m)
        for t in st(m).trades():
            if t["bot"] != name:
                continue
            tags = [x for x in (t.get("tags") or "").split(",") if x]
            rows.append({"mode": m, "id": t["id"], "bot": name, "day": t["day"], "buy_time": t["buy_time"],
                         "contract": t["contract"], "side": t["side"], "qty": t["qty"], "buy_price": t["buy_price"],
                         "sell_price": t["sell_price"], "pnl": t["pnl"], "pnl_pct": t["pnl_pct"], "status": t["status"],
                         "exit_reason": t["exit_reason"], "virtual": t.get("kind") == "virtual",
                         "note": t.get("note") or "", "tags": tags})
    stats: dict[str, dict] = {}
    for r in rows:
        if r["status"] != "closed" or r["virtual"]:
            continue
        for x in r["tags"] or ["(sin etiqueta)"]:
            s = stats.setdefault(x, {"tag": x, "n": 0, "pnl": 0.0, "wins": 0})
            s["n"] += 1
            s["pnl"] = round(s["pnl"] + (r["pnl"] or 0), 2)
            s["wins"] += (r["pnl"] or 0) > 0
    rows.sort(key=lambda r: r["buy_time"] or "", reverse=True)
    if tag:
        rows = [r for r in rows if tag in r["tags"] or (tag == "(sin etiqueta)" and not r["tags"])]
    return {"trades": rows[:limit], "total": len(rows),
            "tags": sorted(stats.values(), key=lambda s: -s["n"]),
            "all_tags": sorted({x for r in rows for x in r["tags"]})}


def register(app: FastAPI, st) -> None:
    # ------------------------------------------------------------------ diario de operaciones
    @app.get("/api/v2/journal")
    def get_journal(tag: str | None = None):
        return journal(st, tag)

    @app.post("/api/v2/journal/{mode}/{trade_id}")
    def set_journal(mode: str, trade_id: int, body: dict = Body(...)):
        if mode not in _modes(st):
            raise HTTPException(400, "mode")
        t = st(mode).set_journal(trade_id, body.get("note"), body.get("tags"))
        if not t:
            raise HTTPException(404, "No existe esa operación.")
        return {"ok": True, "note": t.get("note") or "", "tags": [x for x in (t.get("tags") or "").split(",") if x]}

    # ------------------------------------------------------------------ informes
    @app.get("/api/v2/reports")
    def get_reports(kind: str = "week", day: str | None = None):
        from datetime import date

        from . import reports
        if kind not in ("week", "month"):
            raise HTTPException(400, "kind")
        try:
            d = date.fromisoformat(day) if day else reports.today()
        except ValueError:
            raise HTTPException(400, "Fecha no válida (usa AAAA-MM-DD).") from None
        rep = reports.build(kind, d, _bots(st))
        return {**rep, "text": reports.text(rep), "settings": reports.settings(st("system"))}

    @app.post("/api/v2/reports/settings")
    def set_reports(body: dict = Body(...)):
        from . import reports
        return reports.save_settings(st("system"), body)

    @app.post("/api/v2/reports/send")
    def send_report(body: dict = Body(...)):
        from . import reports
        from .telegram import Telegram
        kind = body.get("kind", "week")
        if kind not in ("week", "month"):
            raise HTTPException(400, "kind")
        tg = Telegram(store=st("system"))
        from . import alerts
        if not tg.enabled and not config.DISCORD_WEBHOOK_URL and not config.NTFY_TOPIC and not alerts.email_ready():
            raise HTTPException(400, "Conecta Telegram, Discord, push o correo para recibir el informe.")
        tg.send(reports.text(reports.build(kind, reports.today(), _bots(st))))
        tg.flush(10)
        return {"ok": True}

    # ------------------------------------------------------------------ Discord y correo
    def alerts_status() -> dict:
        from . import alerts
        from .connections import mask
        return {"discord": {"url": mask(config.DISCORD_WEBHOOK_URL)},
                "email": {"host": config.SMTP_HOST, "port": config.SMTP_PORT or "587", "user": config.SMTP_USER,
                          "password": bool(config.SMTP_PASSWORD), "to": config.ALERT_EMAIL_TO, "ready": alerts.email_ready()},
                "push": {"topic": config.NTFY_TOPIC or None, "server": config.NTFY_SERVER or alerts.NTFY_DEFAULT},
                "errors": dict(alerts.FORWARD.last_error)}

    @app.get("/api/v2/alerts")
    def get_alerts():
        return alerts_status()  # el canal de push se enseña: hace falta para suscribirse desde el móvil

    @app.post("/api/v2/alerts/discord")
    def set_discord(body: dict = Body(...)):
        from . import alerts
        url = (body.get("url") or "").strip()
        if url and not alerts.DISCORD_RE.fullmatch(url):
            raise HTTPException(400, "Eso no parece un webhook de Discord (https://discord.com/api/webhooks/…). "
                                     "En Discord: ajustes del canal → Integraciones → Webhooks → Copiar URL.")
        if url:
            try:
                alerts.discord_send(url, out("✅ <b>Paper Desk</b> conectado: aquí llegarán los avisos."))
            except Exception:  # noqa: BLE001
                raise HTTPException(400, "Discord no aceptó el mensaje de prueba: revisa el webhook.") from None
        config.save_env({"DISCORD_WEBHOOK_URL": url})
        return alerts_status()

    @app.post("/api/v2/alerts/email")
    def set_email(body: dict = Body(...)):
        from . import alerts
        if body.get("remove"):
            config.save_env({k: "" for k in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "ALERT_EMAIL_TO")})
            return alerts_status()
        host = (body.get("host") or "").strip()
        user = (body.get("user") or "").strip()
        to = (body.get("to") or user).strip()
        try:
            port = int(body.get("port") or 587)
        except (TypeError, ValueError):
            port = 0
        pw = body.get("password") or ""  # vacío = mantener la guardada
        if not (host and "." in host and " " not in host) or port not in (25, 465, 587, 2525):
            raise HTTPException(400, "Pon el servidor de correo (por ejemplo smtp.gmail.com) y el puerto (587 o 465).")
        if not (alerts.EMAIL_RE.fullmatch(user) and alerts.EMAIL_RE.fullmatch(to)):
            raise HTTPException(400, "Revisa las direcciones de correo.")
        old = {k: getattr(config, k) for k in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "ALERT_EMAIL_TO")}
        new = {"SMTP_HOST": host, "SMTP_PORT": str(port), "SMTP_USER": user, "ALERT_EMAIL_TO": to,
               "SMTP_PASSWORD": pw or config.SMTP_PASSWORD}
        if not new["SMTP_PASSWORD"]:
            raise HTTPException(400, "Falta la contraseña (en Gmail, una «contraseña de aplicación»).")
        for k, v in new.items():  # se prueba antes de guardar
            setattr(config, k, v)
        try:
            alerts.email_send(out("Paper Desk · correo conectado"), out("✅ A partir de ahora te llegarán aquí los avisos importantes "
                              "y los informes semanales y mensuales de Paper Desk."))
        except Exception as e:  # noqa: BLE001
            for k, v in old.items():
                setattr(config, k, v)
            msg = str(e).lower()
            hint = ("el servidor no acepta el usuario o la contraseña (en Gmail hace falta una contraseña de aplicación)"
                    if "auth" in msg or "535" in msg or "534" in msg else "no pude conectar con el servidor de correo")
            raise HTTPException(400, f"No se pudo enviar el correo de prueba: {hint}.") from None
        config.save_env(new)
        return alerts_status()

    # ------------------------------------------------------------------ acceso desde el móvil
    def remote_status(request: Request) -> dict:
        from . import remote
        local = remote.is_local(request.client.host if request.client else "")
        port = config.DASHBOARD_PORT
        out = {"enabled": config.REMOTE_ACCESS, "listening": getattr(app.state, "bind_host", None) == "0.0.0.0",
               "local": local, "port": port}
        if local:  # el código solo se enseña en este ordenador
            out["ips"] = remote.lan_ips()
            out["token"] = config.PANEL_TOKEN or None
        return out

    @app.get("/api/v2/remote")
    def get_remote(request: Request):
        return remote_status(request)

    @app.post("/api/v2/remote")
    def set_remote(request: Request, body: dict = Body(...)):
        from . import remote
        if not remote.is_local(request.client.host if request.client else ""):
            raise HTTPException(403, "Esto solo se puede cambiar desde el ordenador donde corre el programa.")
        vals = {}
        if "enabled" in body:
            vals["REMOTE_ACCESS"] = "1" if body["enabled"] else ""
            if body["enabled"] and not config.PANEL_TOKEN:
                vals["PANEL_TOKEN"] = remote.new_token()
        if body.get("rotate"):
            vals["PANEL_TOKEN"] = remote.new_token()  # los dispositivos ya conectados tendrán que volver a entrar
        if vals:
            config.save_env(vals)
        return remote_status(request)
