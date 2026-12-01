"""Historial → Operaciones: todas las operaciones de todos los bots con filtros, notas y etiquetas, y el CSV para leer.

    GET /api/v2/trades       ?bot=&from=&to=&result=&side=&reason=&tag=&kind=&q=&sort=&page=&size=
    GET /api/v2/trades.csv   los mismos filtros; columnas en español (se abre en Excel)
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response

from . import config

NO_TAG = "(sin etiqueta)"
SORTS = ("new", "old", "best", "worst")


def rows_of(st) -> list[dict]:
    from .web import bot_name
    from .web_product import _modes
    out = []
    for m in _modes(st):
        name = bot_name(m)
        for t in st(m).trades():
            if t["bot"] != name:
                continue
            out.append({"mode": m, "id": t["id"], "bot": name, "day": t["day"], "buy_time": t["buy_time"], "sell_time": t["sell_time"],
                        "contract": t["contract"], "side": t["side"], "qty": t["qty"], "buy_price": t["buy_price"],
                        "sell_price": t["sell_price"], "pnl": t["pnl"], "pnl_pct": t["pnl_pct"], "held_s": t["held_s"],
                        "status": t["status"], "exit_reason": t["exit_reason"], "virtual": t.get("kind") == "virtual",
                        "note": t.get("note") or "", "tags": [x for x in (t.get("tags") or "").split(",") if x]})
    return out


def _date(v: str | None) -> str | None:
    if not v:
        return None
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise HTTPException(400, "Fecha no válida (usa AAAA-MM-DD).") from None


def pick(rows: list[dict], bot=None, date_from=None, date_to=None, result=None, side=None, reason=None, tag=None, kind="real",
         q=None, sort="new") -> list[dict]:
    a, b = _date(date_from), _date(date_to)
    words = (q or "").lower().split()
    out = []
    for r in rows:
        if bot and r["mode"] != bot:
            continue
        if kind != "all" and r["virtual"] != (kind == "virtual"):
            continue
        if (a and (r["day"] or "") < a) or (b and (r["day"] or "") > b):
            continue
        p, closed = r["pnl"] or 0, r["status"] == "closed"
        if (result == "win" and not (closed and p > 0)) or (result == "loss" and not (closed and p <= 0)) or (result == "open" and closed):
            continue
        if (side == "long" and r["side"] != "CALL") or (side == "short" and r["side"] != "PUT"):
            continue
        if reason and r["exit_reason"] != reason:
            continue
        if tag and not (tag in r["tags"] or (tag == NO_TAG and not r["tags"])):
            continue
        if words:
            text = " ".join([r["bot"], r["contract"] or "", r["note"], *r["tags"]]).lower()
            if not all(w in text for w in words):
                continue
        out.append(r)
    out.sort(key=lambda r: r["buy_time"] or "", reverse=sort != "old")
    if sort in ("best", "worst"):  # las abiertas, al final
        out.sort(key=lambda r: (r["status"] != "closed", -(r["pnl"] or 0) if sort == "best" else (r["pnl"] or 0)))
    return out


def stats(rows: list[dict]) -> dict:
    """Resumen de las operaciones filtradas: las cerradas de verdad (si solo hay virtuales, el de las virtuales)."""
    closed = [r for r in rows if r["status"] == "closed"]
    real = [r for r in closed if not r["virtual"]]
    use = real or closed
    ps = [r["pnl"] or 0 for r in use]
    gain, loss = sum(p for p in ps if p > 0), -sum(p for p in ps if p < 0)
    return {"n": len(ps), "pnl": round(sum(ps), 2), "wins": sum(p > 0 for p in ps), "avg": round(sum(ps) / len(ps), 2) if ps else None,
            "best": round(max(ps), 2) if ps else None, "worst": round(min(ps), 2) if ps else None,
            "pf": round(gain / loss, 2) if loss else None, "virtual_only": bool(closed and not real)}


def options(rows: list[dict]) -> dict:
    tags: dict[str, dict] = {}
    for r in rows:
        if r["status"] != "closed" or r["virtual"]:
            continue
        for x in r["tags"] or [NO_TAG]:
            s = tags.setdefault(x, {"tag": x, "n": 0, "pnl": 0.0, "wins": 0})
            s["n"] += 1
            s["pnl"] = round(s["pnl"] + (r["pnl"] or 0), 2)
            s["wins"] += (r["pnl"] or 0) > 0
    return {"bots": [{"mode": m, "name": n} for m, n in dict.fromkeys((r["mode"], r["bot"]) for r in rows)],
            "reasons": sorted({r["exit_reason"] for r in rows if r["exit_reason"]}),
            "tags": sorted(tags.values(), key=lambda s: -s["n"]), "all_tags": sorted({x for r in rows for x in r["tags"]}),
            "virtual": any(r["virtual"] for r in rows)}


def safe_cell(v):
    """Un texto que empieza por = + - @ se abriría como fórmula en Excel: se le pone un apóstrofo delante."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def to_csv(rows: list[dict]) -> str:
    from .telegram import REASONS
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", lineterminator="\r\n")  # ; y coma decimal: lo que espera Excel en español
    w.writerow(["Fecha", "Bot", "Apuesta", "ETF", "Cantidad", "Hora de compra", "Precio de compra", "Hora de venta", "Precio de venta",
                "Minutos", "Resultado $", "Resultado %", "Motivo de la venta", "Tipo", "Etiquetas", "Nota"])
    hm = lambda t: t[11:16] if t else ""  # noqa: E731
    num = lambda x, d: "" if x is None else round(x, d)  # noqa: E731
    for r in rows:
        done = r["status"] == "closed"
        w.writerow([str(x).replace(".", ",") if isinstance(x, float) else safe_cell(x) for x in (
            r["day"], r["bot"], "sube" if r["side"] == "CALL" else "baja", r["contract"], num(r["qty"], 6), hm(r["buy_time"]),
            num(r["buy_price"], 4), hm(r["sell_time"]), num(r["sell_price"], 4), num((r["held_s"] or 0) / 60, 1) if done else "",
            num(r["pnl"], 2) if done else "", num((r["pnl_pct"] or 0) * 100, 2) if done else "",
            REASONS.get(r["exit_reason"], r["exit_reason"] or "") if done else "abierta", "solo aviso" if r["virtual"] else "paper",
            ", ".join(r["tags"]), r["note"])])
    return "﻿" + buf.getvalue()  # marca UTF-8: Excel enseña bien los acentos


def register(app: FastAPI, st) -> None:
    from fastapi import Query

    def select(bot, date_from, date_to, result, side, reason, tag, kind, q, sort):
        if kind not in ("real", "virtual", "all") or sort not in SORTS:
            raise HTTPException(400, "Filtro no válido.")
        rows = rows_of(st)
        return rows, pick(rows, bot, date_from, date_to, result, side, reason, tag, kind, (q or "")[:80], sort)

    @app.get("/api/v2/trades")
    def trades(bot: str | None = None, date_from: str | None = Query(None, alias="from"), date_to: str | None = Query(None, alias="to"),
               result: str | None = None, side: str | None = None, reason: str | None = None, tag: str | None = None,
               kind: str = "real", q: str | None = None, sort: str = "new", page: int = 1, size: int = 25):
        rows, out = select(bot, date_from, date_to, result, side, reason, tag, kind, q, sort)
        size = max(5, min(size, 100))
        pages = max(1, -(-len(out) // size))
        page = max(1, min(page, pages))
        return {"rows": out[(page - 1) * size: page * size], "total": len(out), "all": len(rows), "page": page, "pages": pages,
                "size": size, "stats": stats(out), "options": options(rows)}

    @app.get("/api/v2/trades.csv")
    def trades_csv(bot: str | None = None, date_from: str | None = Query(None, alias="from"), date_to: str | None = Query(None, alias="to"),
                   result: str | None = None, side: str | None = None, reason: str | None = None, tag: str | None = None,
                   kind: str = "all", q: str | None = None, sort: str = "new"):
        _, out = select(bot, date_from, date_to, result, side, reason, tag, kind, q, sort)
        name = f"operaciones_{datetime.now(config.ET).date().isoformat()}.csv"
        return Response(to_csv(out), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})
