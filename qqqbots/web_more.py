"""Versiones de los bots, informes para guardar (PDF y CSV fiscal), galería comprobada y avisos push.

    GET  /api/v2/versions/{mode}               POST /api/v2/versions/{mode}/restore {id}
    GET  /api/v2/report.pdf?from=&to=&lang=    GET  /api/v2/taxes.csv?year=
    GET  /api/v2/gallery/checks                POST /api/v2/gallery/check {file}
    POST /api/v2/alerts/push {topic, server}   ("" = quitar)   ·   POST /api/v2/alerts/push/new
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import secrets
import threading
from datetime import date, datetime, timedelta

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import Response

from . import config, versions

_lock = threading.Lock()
TOPIC_RE = re.compile(r"[A-Za-z0-9_-]{16,64}")
SERVER_RE = re.compile(r"https?://[A-Za-z0-9.-]{1,200}(:\d{2,5})?")


def _day(v: str | None, default: date) -> date:
    if not v:
        return default
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise HTTPException(400, "Fecha no válida (usa AAAA-MM-DD).") from None


def real_trades(st) -> list[dict]:
    """Operaciones cerradas con dinero de la cuenta (las de "solo avisar" no), de todos los bots, también los retirados."""
    from . import custom_bots as CB
    from .noise_live import SPECS
    out = []
    for m in [*SPECS, *(b["id"] for b in CB.load_all(include_archived=True))]:
        if m not in SPECS and not (config.DATA_DIR / f"{m}.db").exists():
            continue
        name = SPECS[m]["name"] if m in SPECS else CB.get(m)["name"]
        out += [{**t, "name": name} for t in st(m).trades() if t["status"] == "closed" and t["bot"] == name and t["kind"] != "virtual"
                and t["sell_time"] and t["sell_price"] and t["buy_price"] and t["qty"]]  # las "cuadradas" sin precio no son una venta
    return sorted(out, key=lambda t: datetime.fromisoformat(t["sell_time"]))


L = {
    "es": {"title": "Informe de resultados", "paper": "Cuenta de prueba (paper): dinero simulado. No es un documento fiscal ni contable.", "period": "Del {a} al {b}", "result": "Resultado", "trades": "Operaciones", "wins": "Ganadoras",
           "pf": "Factor de beneficio", "best": "Mejor operación", "worst": "Peor operación", "dd": "Peor caída acumulada", "curve": "Ganancia acumulada ($)", "bybot": "Por bot", "bymonth": "Por mes", "list": "Todas las operaciones", "bot": "Bot", "month": "Mes",
           "buy": "Compra", "sell": "Venta", "etf": "ETF", "qty": "Cantidad", "in": "Precio", "none": "Sin operaciones cerradas en este periodo.", "why": "Motivo", "made": "Hecho con Paper Desk el {d}"},
    "en": {"title": "Results report", "paper": "Test (paper) account: simulated money. Not a tax or accounting document.", "period": "From {a} to {b}", "result": "Result", "trades": "Trades", "wins": "Winners",
           "pf": "Profit factor", "best": "Best trade", "worst": "Worst trade", "dd": "Worst cumulative drop", "curve": "Cumulative profit ($)", "bybot": "By bot", "bymonth": "By month", "list": "All trades", "bot": "Bot", "month": "Month",
           "buy": "Bought", "sell": "Sold", "etf": "ETF", "qty": "Quantity", "in": "Price", "none": "No closed trades in this period.", "why": "Reason", "made": "Made with Paper Desk on {d}"},
}


def money(x: float) -> str:
    return f"{'+' if x >= 0 else '-'}${abs(x):,.2f}"


def build_pdf(trades: list[dict], a: date, b: date, lang: str = "es", today: date | None = None) -> bytes:
    from .notify_en import REASONS as EN
    from .pdf import Pdf
    from .telegram import REASONS
    t = L["en" if lang == "en" else "es"]
    today = today or datetime.now(config.ET).date()
    doc = Pdf(f"Paper Desk · {t['title']}", f"Paper Desk · {t['paper']}")
    doc.text("Paper Desk", 11, color=(0.57, 0.36, 0.0), gap=2)
    doc.text(t["title"], 20, True, gap=4)
    doc.text(t["period"].format(a=a.isoformat(), b=b.isoformat()), 10.5, gap=2)
    doc.text(t["paper"] + " " + t["made"].format(d=today.isoformat()) + ".", 8.5, color=(0.4, 0.37, 0.32), gap=10)
    if not trades:
        doc.text(t["none"], 11)
        return doc.build()
    ps = [x["pnl"] or 0.0 for x in trades]
    gain, loss = sum(p for p in ps if p > 0), -sum(p for p in ps if p < 0)
    cum, peak, dd, curve = 0.0, 0.0, 0.0, [0.0]
    for p in ps:
        cum += p
        peak = max(peak, cum)
        dd = min(dd, cum - peak)
        curve.append(round(cum, 2))
    facts = [(t["result"], money(cum)), (t["trades"], len(ps)), (t["wins"], f"{round(sum(p > 0 for p in ps) / len(ps) * 100)} %"), (t["pf"], f"{gain / loss:.2f}" if loss else "-"),
             (t["best"], money(max(ps))), (t["worst"], money(min(ps))), (t["dd"], money(dd))]
    doc.table(["", ""], [[k, v] for k, v in facts], [0.6, 0.4], {1}, 10)
    doc.text(t["curve"], 10, True, gap=2)
    doc.chart(curve)
    color = lambda r, i: (0.1, 0.45, 0.28) if str(r[i]).startswith("+$") else (0.71, 0.19, 0.16) if str(r[i]).startswith("-$") else None  # noqa: E731
    for key, label, f in (("bybot", t["bot"], lambda x: x["name"]), ("bymonth", t["month"], lambda x: x["sell_time"][:7])):
        doc.text(t[key], 12, True, gap=0)
        groups: dict[str, list[float]] = {}
        for x in trades:
            groups.setdefault(f(x), []).append(x["pnl"] or 0.0)
        rows = [[k, len(v), f"{round(sum(p > 0 for p in v) / len(v) * 100)} %", money(sum(v))] for k, v in sorted(groups.items())]
        doc.table([label, t["trades"], t["wins"], t["result"]], rows, [0.46, 0.18, 0.18, 0.18], {1, 2, 3}, colors=color)
    doc.text(t["list"], 12, True, gap=0)
    why = lambda r: (EN.get(REASONS.get(r, r), r) if lang == "en" else REASONS.get(r, r or ""))  # noqa: E731
    rows = [[x["buy_time"][:16].replace("T", " "), x["sell_time"][:16].replace("T", " "), x["name"], x["contract"], f"{x['qty']:g}", f"{x['buy_price']:.2f} - {x['sell_price']:.2f}", why(x["exit_reason"]), money(x["pnl"] or 0)] for x in trades]
    doc.table([t["buy"], t["sell"], t["bot"], t["etf"], t["qty"], t["in"], t["why"], t["result"]], rows, [0.155, 0.155, 0.15, 0.085, 0.085, 0.14, 0.13, 0.10], {4, 5, 7}, 7, color)
    return doc.build()


def tax_csv(trades: list[dict], year: int) -> str:
    """Una fila por operación cerrada ese año (fecha de venta en Nueva York): lo que pide cualquier programa o asesor."""
    from .web_history import safe_cell
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    w.writerow(["Símbolo", "Cantidad", "Fecha de compra", "Fecha de venta", "Coste $", "Ingreso $", "Ganancia o pérdida $", "Días", "Bot", "Cuenta"])
    tot = [0.0, 0.0, 0.0]
    num = lambda v: f"{v:.2f}".replace(".", ",")  # noqa: E731
    for t in trades:
        if t["sell_time"][:4] != str(year):
            continue
        cost, inc = t["qty"] * t["buy_price"], t["qty"] * t["sell_price"]
        pnl = t["pnl"] if t["pnl"] is not None else inc - cost
        tot = [tot[0] + cost, tot[1] + inc, tot[2] + pnl]
        days = (date.fromisoformat(t["sell_time"][:10]) - date.fromisoformat(t["buy_time"][:10])).days
        w.writerow([safe_cell(t["contract"]), f"{t['qty']:g}".replace(".", ","), t["buy_time"][:10], t["sell_time"][:10], num(cost), num(inc), num(pnl), days, safe_cell(t["name"]), "PAPER (dinero simulado)"])
    w.writerow(["TOTAL", "", "", "", *(num(x) for x in tot), "", "", ""])
    return "﻿" + buf.getvalue()


# ============================================================================= galería comprobada

def checks_file():
    return config.DATA_DIR / "gallery_checks.json"


def load_checks() -> dict:
    try:
        x = json.loads(checks_file().read_text(encoding="utf-8"))
        return x if isinstance(x, dict) else {}
    except (OSError, ValueError):
        return {}


def rules_hash(rules: dict) -> str:
    return hashlib.sha256(json.dumps(rules, sort_keys=True).encode()).hexdigest()[:16]


def register(app: FastAPI, st) -> None:
    # ------------------------------------------------------------------ versiones
    def current(mode: str):
        """(reglas o configuración de ahora, su texto, nombre del bot)."""
        from . import custom_bots as CB
        from . import custom_rules as CR
        from .web_noise import bot_meta
        s = st(mode)
        meta = bot_meta(s, mode)
        if meta["kind"] == "custom":
            return CR.validate(CB.get(mode)["rules"]), meta["rules"], meta["spec"]["name"]
        return meta["cfg"], meta["rules"], meta["spec"]["name"]

    @app.get("/api/v2/versions/{mode}")
    def list_versions(mode: str):
        if mode == "system":
            raise HTTPException(400, "mode")
        cur, text, name = current(mode)
        from . import custom_rules as CR
        from . import noise_rules as R
        from .noise_live import SPECS
        labels = {f["key"]: f["label"] for g in R.SCHEMA for f in g["fields"]} if mode in SPECS else {}
        return {"bot": name, "now": text, "labels": labels, "list": versions.listing(st(mode), name, cur, (lambda d: d) if mode in SPECS else CR.validate)}

    @app.post("/api/v2/versions/{mode}/restore")
    def restore_version(mode: str, body: dict = Body(...)):
        from . import custom_bots as CB
        if mode == "system":
            raise HTTPException(400, "mode")
        s = st(mode)
        v = versions.get(s, str(body.get("id") or ""))
        if not v:
            raise HTTPException(404, "Esa versión ya no existe.")
        post = {r.path: r.endpoint for r in app.routes if "POST" in (getattr(r, "methods", None) or ())}
        when = (v["at"] or "")[:16].replace("T", " ") or "la primera"
        if CB.exists(mode):  # por el mismo camino que al guardar: comprueba la operación abierta y apunta una versión nueva
            post["/api/v2/custom/{bot_id}"](mode, {"rules": v["data"], "version_note": f"Vuelta a la versión del {when}"})
        else:
            post["/api/v2/config/{mode}"](mode, {"config": v["data"], "version_note": f"Vuelta a la versión del {when}"})
        return {"ok": True}

    # ------------------------------------------------------------------ informes
    @app.get("/api/v2/report.pdf")
    def report_pdf(date_from: str | None = None, date_to: str | None = None, lang: str = "es"):
        today = datetime.now(config.ET).date()
        a, b = _day(date_from, today.replace(month=1, day=1)), _day(date_to, today)
        if a > b:
            raise HTTPException(400, "La primera fecha es posterior a la segunda.")
        tr = [t for t in real_trades(st) if a.isoformat() <= t["sell_time"][:10] <= b.isoformat()]
        return Response(build_pdf(tr, a, b, lang), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="paper-desk_{a.isoformat()}_{b.isoformat()}.pdf"'})

    @app.get("/api/v2/taxes.csv")
    def taxes(year: int):
        if not 2015 <= year <= 2100:
            raise HTTPException(400, "Año no válido.")
        return Response(tax_csv(real_trades(st), year), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="operaciones_{year}.csv"'})

    @app.get("/api/v2/report-years")
    def years():
        y = sorted({t["sell_time"][:4] for t in real_trades(st)}, reverse=True)
        return {"years": y, "today": datetime.now(config.ET).date().isoformat()}

    # ------------------------------------------------------------------ galería comprobada
    @app.get("/api/v2/gallery/checks")
    def gallery_checks():
        from . import custom_rules as CR
        from .web_custom import gallery
        saved, out = load_checks(), {}
        for g in gallery():
            c = saved.get(g["file"])
            if c and c.get("hash") == rules_hash(CR.validate(g["doc"]["rules"])):
                out[g["file"]] = c  # si alguien cambia el archivo, el resultado guardado deja de valer
        return out

    @app.post("/api/v2/gallery/check")
    def gallery_check(body: dict = Body(...)):
        """Simula aquí, con los datos de esta persona, un bot de la galería: 3 años, costes realistas y la comprobación."""
        from . import custom_rules as CR
        from . import lab
        from .costs import Costs
        from .web_custom import gallery
        from .web_noise import _sim_data
        g = next((x for x in gallery() if x["file"] == body.get("file")), None)
        if not g:
            raise HTTPException(404, "Ese bot no está en la galería.")
        rules = CR.validate(g["doc"]["rules"])
        if rules.get("source") not in (None, "rules"):
            raise HTTPException(400, "Este bot no decide con reglas propias: no se puede simular.")
        try:
            q, etf, bull, bear = _sim_data({"und": rules["und"], "pairs": CR.UNDERLYINGS[rules["und"]]["pairs"]}, rules["leverage"])
            dd = CR.daily_data(rules)
            start, end = lab.period_dates(sorted(q), "3y", "3y")
            costs = Costs("realista")
            res = CR.simulate(q, etf, rules, start, end, capital=100.0, compound=False, costs=costs, daily=dd)
            val = CR.validation(q, etf, rules, costs=costs, daily=dd)
            rep = lab.report(res, 100.0, False, start, end, rules["und"], f"{bull} / {bear or '—'}", q, None, None)
        except HTTPException:
            raise
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, f"No se pudo comprobar: {str(e)[:150]}") from None
        bench = rep.get("benchmark") or {}
        c = {"hash": rules_hash(rules), "at": datetime.now(config.ET).isoformat(), "from": start.isoformat(), "to": end.isoformat(), "verdict": val["verdict"],
             "why": val["why"], "pnl": rep["pnl"], "n": rep["n"], "pf": rep["pf"], "win_rate": rep["win_rate"], "max_dd_pct": rep["max_dd_pct"],
             "bench_pct": bench.get("pct"), "demo": config.DEMO}
        with _lock:
            saved = load_checks()
            saved[g["file"]] = c
            tmp = checks_file().with_suffix(".tmp")
            tmp.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, checks_file())
        return c

    # ------------------------------------------------------------------ push (ntfy)
    @app.post("/api/v2/alerts/push")
    def set_push(body: dict = Body(...)):
        from . import alerts
        topic = (body.get("topic") or "").strip()
        server = (body.get("server") or alerts.NTFY_DEFAULT).strip().rstrip("/")
        if not topic:
            config.save_env({"NTFY_TOPIC": "", "NTFY_SERVER": ""})
            return {"topic": None}
        if not TOPIC_RE.fullmatch(topic):
            raise HTTPException(400, "El canal tiene que tener entre 16 y 64 letras, números, guiones o rayas bajas: es como una contraseña.")
        if not SERVER_RE.fullmatch(server):
            raise HTTPException(400, "La dirección del servidor no es válida (por ejemplo, https://ntfy.sh).")
        from .notify_en import out
        try:
            alerts.push_send(out("🔔 Mensaje de prueba de Paper Desk: los avisos push funcionan."), server, topic)
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "No pude enviar el mensaje de prueba: revisa la dirección del servidor y tu conexión.") from None
        config.save_env({"NTFY_TOPIC": topic, "NTFY_SERVER": "" if server == alerts.NTFY_DEFAULT else server})
        return {"topic": topic, "server": server}

    @app.post("/api/v2/alerts/push/new")
    def new_topic():
        return {"topic": "paperdesk-" + secrets.token_urlsafe(18).replace("_", "x").replace("-", "y")}
