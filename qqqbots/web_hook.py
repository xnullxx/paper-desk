"""Señales de TradingView (webhooks): un bot creado puede recibir sus decisiones desde alertas de TradingView.

    GET  /api/v2/hook-info           dirección secreta para pegar en TradingView (se crea la primera vez)
    POST /api/v2/hook-info/rotate    cambiar la clave secreta (la dirección anterior deja de funcionar)
    POST /api/v2/hook/{secreto}      lo que envía TradingView. Mensaje (JSON):
         {"bot": "cb_xxxxxx", "position": "{{strategy.market_position}}"}   long / short / flat (recomendado)
         {"bot": "cb_xxxxxx", "action": "buy"}                              buy / sell / short / cover / close
       Con "test": true solo comprueba el mensaje, sin operar.

Es la única ruta del panel que acepta llamadas de fuera de este ordenador (por ejemplo a través de un túnel
como Cloudflare Tunnel); exige la clave secreta y tiene un límite de 60 señales por minuto.
"""
from __future__ import annotations

import hmac
import json
import secrets
import threading
import time
from collections import deque

from fastapi import Body, FastAPI, HTTPException, Request

HOOK_PREFIX = "/api/v2/hook/"
_RATE = deque()
_LOCK = threading.Lock()


def target_of(msg: dict, current: str | None) -> str | None:
    """Posición deseada: "long", "short" o "flat". `current` = "long"/"short"/None (la del bot ahora)."""
    pos = str(msg.get("position") or "").strip().lower()
    if pos in ("long", "short", "flat"):
        return pos
    act = str(msg.get("action") or "").strip().lower()
    if act in ("buy", "long"):
        return "long"
    if act == "short":
        return "short"
    if act in ("close", "exit", "flat"):
        return "flat"
    if act == "cover":
        return "flat" if current == "short" else None
    if act == "sell":  # en una estrategia de solo compras, "sell" cierra; si ya estaba plano, no hace nada
        return "flat"
    return None


def parse(raw: bytes) -> dict:
    """JSON, o texto tipo "buy cb_123abc"."""
    text = raw.decode("utf-8", "replace").strip()
    try:
        d = json.loads(text)
        if isinstance(d, dict):
            return d
    except ValueError:
        pass
    words = text.replace(",", " ").split()
    out = {}
    for w in words:
        if w.startswith("cb_"):
            out["bot"] = w
        elif w.lower() in ("long", "short", "flat"):
            out["position"] = w.lower()
        elif w.lower() in ("buy", "sell", "cover", "close", "exit"):
            out["action"] = w.lower()
    return out


def register(app: FastAPI, st) -> None:
    from . import custom_bots as CB

    def secret() -> str:
        system = st("system")
        s = system.get_meta("hook_secret")
        if not s:
            s = secrets.token_urlsafe(18)
            system.set_meta("hook_secret", s)
        return s

    @app.get("/api/v2/hook-info")
    def hook_info():
        s = secret()
        return {"path": f"{HOOK_PREFIX}{s}", "example": {"bot": "cb_xxxxxx", "position": "{{strategy.market_position}}"}}

    @app.post("/api/v2/hook-info/rotate")
    def rotate():
        st("system").set_meta("hook_secret", secrets.token_urlsafe(18))
        return hook_info()

    @app.post(HOOK_PREFIX + "{key}")
    async def hook(key: str, request: Request):
        if not hmac.compare_digest(key, secret()):
            raise HTTPException(404)
        with _LOCK:
            now = time.time()
            while _RATE and now - _RATE[0] > 60:
                _RATE.popleft()
            if len(_RATE) >= 60:
                raise HTTPException(429, "Demasiadas señales en un minuto.")
            _RATE.append(now)
        msg = parse(await request.body())
        bot = CB.get(str(msg.get("bot") or "")) if str(msg.get("bot") or "").startswith("cb_") else None
        if not bot or bot.get("archived"):
            raise HTTPException(400, "Falta el id del bot (\"bot\": \"cb_…\") o ese bot no existe.")
        if (bot.get("rules") or {}).get("source") != "webhook":
            raise HTTPException(400, f"El bot {bot['name']} no está configurado para recibir señales de TradingView.")
        s = st(bot["id"])
        pos = (s.statuses().get(bot["name"], {}) or {}).get("position")
        current = None if not pos else ("long" if pos.get("side") == "CALL" else "short")
        tgt = target_of(msg, current)
        if tgt is None:
            raise HTTPException(400, "No entiendo la señal: usa \"position\": long/short/flat o \"action\": buy/sell/short/cover/close.")
        if msg.get("test"):
            s.event("desk", "signal", f"señal de prueba recibida ({tgt}): no opera")
            return {"ok": True, "test": True, "bot": bot["name"], "target": tgt}
        s.push_command("signal", json.dumps({"target": tgt, "raw": {k: str(v)[:40] for k, v in msg.items()}}), src="tradingview")
        s.event("desk", "signal", f"señal de TradingView: {tgt}")
        return {"ok": True, "bot": bot["name"], "target": tgt}

    @app.post("/api/v2/custom/{bot_id}/hook-test")
    def hook_test(bot_id: str, body: dict = Body(...)):
        """Prueba desde el panel: comprueba que el bot acepta señales (sin operar)."""
        bot = CB.get(bot_id)
        if not bot:
            raise HTTPException(404)
        if (bot.get("rules") or {}).get("source") != "webhook":
            raise HTTPException(400, "Guarda primero el bot con «Señales de TradingView» como origen.")
        tgt = target_of(body, None) or "long"
        st(bot_id).event("desk", "signal", f"señal de prueba desde el panel ({tgt}): no opera")
        return {"ok": True, "test": True, "target": tgt}
