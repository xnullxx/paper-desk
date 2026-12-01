"""Historial de versiones de cada bot: cada vez que se guardan reglas distintas se apunta una, con lo que hizo mientras
estuvo en uso, y se puede volver a cualquiera. Se guarda en la base del bot (meta "versions"); las más viejas se quitan."""
from __future__ import annotations

import json
import secrets
from datetime import datetime

from . import config

KEEP = 60


def load(store) -> list[dict]:
    try:
        x = json.loads(store.get_meta("versions") or "[]")
        return [v for v in x if isinstance(v, dict) and isinstance(v.get("data"), dict)] if isinstance(x, list) else []
    except ValueError:
        return []


def add(store, old: dict | None, new: dict, text: str, old_text: str = "", note: str = "", at: datetime | None = None) -> None:
    """Apunta `new`. La primera vez apunta también lo que había antes, para poder volver. Sin cambios no hace nada."""
    rows = load(store)
    at = (at or datetime.now(config.ET)).isoformat()
    if not rows and old is not None:
        rows.append({"id": secrets.token_hex(4), "at": None, "note": "Antes del primer cambio", "text": old_text, "data": old})
    if rows and rows[-1]["data"] == new:
        return
    rows.append({"id": secrets.token_hex(4), "at": at, "note": note, "text": text, "data": new})
    store.set_meta("versions", json.dumps(rows[-KEEP:], ensure_ascii=False))


def diff(a, b, path: str = "") -> list[dict]:
    """Qué cambia entre dos versiones: [{"path", "from", "to"}]. Las listas se comparan enteras."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b), key=str):
            out += diff(a.get(k), b.get(k), f"{path}.{k}" if path else str(k))
        return out
    return [] if a == b else [{"path": path, "from": a, "to": b}]


def listing(store, bot: str, current: dict, norm=lambda d: d) -> list[dict]:
    """`norm` pone al día unas reglas guardadas hace tiempo (opciones nuevas con su valor por defecto). De la más reciente a la más vieja, con las operaciones cerradas (de verdad) que hizo cada una."""
    rows = load(store)
    trades = [t for t in store.trades() if t["bot"] == bot and t["status"] == "closed" and t["kind"] != "virtual"]
    stamp = lambda s: datetime.fromisoformat(s)  # noqa: E731
    out = []
    for i, v in enumerate(rows):
        a, b = v["at"], rows[i + 1]["at"] if i + 1 < len(rows) else None
        mine = [t for t in trades if (not a or stamp(t["buy_time"]) >= stamp(a)) and (not b or stamp(t["buy_time"]) < stamp(b))]
        ps = [t["pnl"] or 0 for t in mine]
        out.append({"id": v["id"], "at": a, "note": v.get("note") or "", "text": v.get("text") or "", "n": len(ps), "pnl": round(sum(ps), 2),
                    "wins": sum(p > 0 for p in ps), "current": i == len(rows) - 1 and norm(v["data"]) == current,
                    "changes": diff(norm(rows[i - 1]["data"]), norm(v["data"]))[:40] if i else []})
    return out[::-1]


def get(store, vid: str) -> dict | None:
    return next((v for v in load(store) if v["id"] == vid), None)
