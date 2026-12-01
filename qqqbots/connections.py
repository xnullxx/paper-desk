"""Conexiones desde el panel (Ajustes → Conexiones): cada persona pone sus claves de Alpaca y su bot de Telegram.

Las claves se comprueban antes de guardarse, se escriben en el .env de este ordenador y nunca se devuelven al
navegador (solo los 4 últimos caracteres). Solo se aceptan claves de una cuenta PAPER de Alpaca.
"""
from __future__ import annotations

import logging
import re
import threading

from fastapi import Body, FastAPI, HTTPException

from . import config
from .notify_en import out

log = logging.getLogger("qqqbots")
_LOCK = threading.Lock()


class SetupError(Exception):
    """Error con un mensaje para la persona (en español, sin datos secretos)."""


def mask(v: str) -> str | None:
    return f"••••{v[-4:]}" if v else None


# ----------------------------------------------------------------------------- comprobaciones

def clean_alpaca(key: str, secret: str) -> tuple[str, str]:
    key, secret = (key or "").strip(), (secret or "").strip()
    if not key or not secret:
        raise SetupError("Pega las dos claves: la clave (API Key) y el secreto (Secret Key).")
    if key.startswith("AK"):
        raise SetupError("Esa clave es de una cuenta REAL de Alpaca (empieza por AK). Este programa solo usa la "
                         "cuenta paper: en Alpaca cambia a «Paper Trading» y genera las claves allí (empiezan por PK).")
    if not re.fullmatch(r"[A-Z0-9]{16,64}", key):
        raise SetupError("La clave no tiene el formato de Alpaca (letras mayúsculas y números, empieza por PK). "
                         "¿Está bien copiada?")
    if not re.fullmatch(r"[A-Za-z0-9]{20,100}", secret):
        raise SetupError("El secreto no tiene el formato de Alpaca (letras y números). ¿Está bien copiado?")
    return key, secret


def check_alpaca(key: str, secret: str) -> dict:
    """Conecta con la cuenta paper de Alpaca con esas claves. Devuelve el saldo; si no, SetupError."""
    from alpaca.trading.client import TradingClient

    try:
        a = TradingClient(key, secret, paper=True).get_account()
    except Exception as e:  # noqa: BLE001
        msg = str(e).lower()
        if any(x in msg for x in ("401", "403", "unauthorized", "forbidden", "access key")):
            raise SetupError("Alpaca no acepta estas claves en la cuenta paper. Comprueba que las copiaste enteras y "
                             "que las generaste en «Paper Trading» (no en la cuenta real).") from None
        raise SetupError("No pude conectar con Alpaca. Revisa tu conexión a internet y vuelve a probar.") from None
    return {"equity": float(a.equity or 0), "buying_power": float(a.buying_power or 0),
            "status": str(getattr(a.status, "value", a.status))}


def clean_token(token: str) -> str:
    token = (token or "").strip()
    if not re.fullmatch(r"\d{5,12}:[A-Za-z0-9_-]{30,50}", token):
        raise SetupError("El token no tiene el formato de Telegram (números, dos puntos y letras, como "
                         "123456789:AAH…). Cópialo entero del mensaje de @BotFather.")
    return token


def tg_call(method: str, token: str, **params) -> dict:
    from .telegram import _call
    try:
        return _call(method, token, **params)["result"]
    except Exception as e:  # noqa: BLE001
        msg = str(e).lower()
        if "unauthorized" in msg or "not found" in msg:
            raise SetupError("Telegram no reconoce ese token. Cópialo otra vez de @BotFather.") from None
        if "conflict" in msg:
            raise SetupError("Telegram está ocupado leyendo mensajes; espera unos segundos y vuelve a probar.") from None
        raise SetupError("No pude conectar con Telegram. Revisa tu conexión y vuelve a probar.") from None


def find_chat(token: str) -> tuple[str, str]:
    """El chat de quien escribió al bot más recientemente (en privado)."""
    chats: dict[str, str] = {}
    for u in tg_call("getUpdates", token):
        msg = u.get("message") or {}
        chat = msg.get("chat") or {}
        if chat.get("type") == "private":
            name = " ".join(x for x in (chat.get("first_name"), chat.get("last_name")) if x) or chat.get("username") or ""
            chats.pop(str(chat["id"]), None)
            chats[str(chat["id"])] = name
    if not chats:
        raise SetupError("Todavía no hay mensajes. Abre tu bot en Telegram, pulsa «Iniciar» (o escríbele «hola») y "
                         "vuelve a pulsar «Buscar mi chat».")
    return list(chats.items())[-1]


# ----------------------------------------------------------------------------- estado

def open_positions(st) -> list[str]:
    """Bots con una operación abierta (no se cambia de cuenta de Alpaca con dinero dentro)."""
    from . import custom_bots as CB
    from .noise_live import SPECS
    out = []
    for mode in [*SPECS, *(b["id"] for b in CB.load_all(include_archived=True))]:
        try:
            if st(mode).open_trades():
                out.append(mode)
        except Exception:  # noqa: BLE001
            pass
    return out


_BOT: dict = {}


def bot_username(token: str) -> str | None:
    """@nombre del bot de Telegram (se pregunta una vez por token)."""
    if not token:
        return None
    if _BOT.get("token") != token:
        try:
            name = tg_call("getMe", token).get("username")
        except SetupError:
            name = None
        _BOT.update(token=token, name=name)
    return _BOT["name"]


def status(with_bot: bool = False) -> dict:
    tok = config.TELEGRAM_BOT_TOKEN
    if config.DEMO:
        return {"demo": True, "alpaca": {"configured": True, "key": "demo", "paper": True}, "fred": {"key": None},
                "telegram": {"token": None, "chat": False, "ready": False, "bot": None}}
    return {
        "alpaca": {"configured": config.has_alpaca(), "key": mask(config.ALPACA_API_KEY),
                   "paper": config.ALPACA_PAPER},
        "fred": {"key": mask(config.FRED_API_KEY)},
        "telegram": {"token": mask(tok), "chat": bool(config.TELEGRAM_CHAT_ID),
                     "ready": bool(tok and config.TELEGRAM_CHAT_ID),
                     "bot": bot_username(tok) if with_bot else _BOT.get("name") if _BOT.get("token") == tok else None},
    }


# ----------------------------------------------------------------------------- rutas

def register(app: FastAPI, st) -> None:
    def fail(e: SetupError):
        raise HTTPException(400, str(e))

    @app.get("/api/v2/setup")
    def get_setup():
        return status(with_bot=True)

    @app.post("/api/v2/setup/alpaca")
    def set_alpaca(body: dict = Body(...)):
        try:
            key, secret = clean_alpaca(body.get("key", ""), body.get("secret", ""))
            busy = open_positions(st)
            if busy and key != config.ALPACA_API_KEY:
                raise SetupError("Hay operaciones abiertas en la cuenta actual. Ciérralas (o espera al cierre del día) "
                                 "antes de cambiar de cuenta.")
            acct = check_alpaca(key, secret)
        except SetupError as e:
            fail(e)
        with _LOCK:
            config.save_env({"ALPACA_API_KEY": key, "ALPACA_SECRET_KEY": secret, "ALPACA_PAPER": "true"})
        log.info("Claves de Alpaca cambiadas desde el panel (%s)", mask(key))
        return {"ok": True, "account": acct, "setup": status()}

    @app.post("/api/v2/setup/alpaca/test")
    def test_alpaca():
        if not config.has_alpaca():
            raise HTTPException(400, "Todavía no hay claves de Alpaca.")
        try:
            return {"ok": True, "account": check_alpaca(config.ALPACA_API_KEY, config.ALPACA_SECRET_KEY)}
        except SetupError as e:
            fail(e)

    @app.post("/api/v2/setup/telegram")
    def set_telegram(body: dict = Body(...)):
        try:
            token = clean_token(body.get("token", ""))
            me = tg_call("getMe", token)
        except SetupError as e:
            fail(e)
        with _LOCK:
            # bot nuevo: el chat hay que volver a buscarlo (es el de quien le escriba a ese bot)
            same = token == config.TELEGRAM_BOT_TOKEN
            config.save_env({"TELEGRAM_BOT_TOKEN": token, **({} if same else {"TELEGRAM_CHAT_ID": ""})})
        _BOT.update(token=token, name=me.get("username"))
        log.info("Bot de Telegram cambiado desde el panel (@%s)", me.get("username"))
        return {"ok": True, "bot": me.get("username"), "setup": status()}

    @app.post("/api/v2/setup/telegram/chat")
    def find_my_chat():
        token = config.TELEGRAM_BOT_TOKEN
        if not token:
            raise HTTPException(400, "Primero guarda el token de tu bot.")
        try:
            chat_id, name = find_chat(token)
            tg_call("sendMessage", token, chat_id=chat_id, parse_mode="HTML",
                    text=out("✅ <b>Paper Desk</b> conectado. Aquí llegarán las operaciones, los avisos y el resumen del día. "
                         "Escribe /ayuda para ver los comandos."))
        except SetupError as e:
            fail(e)
        with _LOCK:
            config.save_env({"TELEGRAM_CHAT_ID": chat_id})
        return {"ok": True, "name": name, "setup": status()}

    @app.post("/api/v2/setup/telegram/test")
    def test_telegram():
        if not (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID):
            raise HTTPException(400, "Telegram todavía no está conectado.")
        try:
            tg_call("sendMessage", config.TELEGRAM_BOT_TOKEN, chat_id=config.TELEGRAM_CHAT_ID,
                    text=out("🔔 Mensaje de prueba desde el panel: Telegram funciona."))
        except SetupError as e:
            fail(e)
        return {"ok": True}

    @app.post("/api/v2/setup/fred")
    def set_fred(body: dict = Body(...)):
        from . import events
        key = (body.get("key") or "").strip()
        if not key:
            with _LOCK:
                config.save_env({"FRED_API_KEY": ""})
            return {"ok": True, "setup": status()}
        if not (len(key) == 32 and key.isalnum()):
            raise HTTPException(400, "La clave de FRED son 32 letras y números. Cópiala de tu cuenta de FRED (API Keys).")
        try:
            ok = events.check_fred_key(key)
        except Exception:  # noqa: BLE001
            raise HTTPException(400, "No pude conectar con FRED. Revisa tu conexión.") from None
        if not ok:
            raise HTTPException(400, "FRED no acepta esa clave.")
        with _LOCK:
            config.save_env({"FRED_API_KEY": key})
        return {"ok": True, "setup": status()}

    @app.get("/api/v2/events")
    def events_info():
        from . import events
        return events.summary()

    @app.post("/api/v2/events/refresh")
    def events_refresh():
        from . import events
        try:
            return {"ok": True, "result": events.refresh_all(force=True), "summary": events.summary()}
        except Exception as e:  # noqa: BLE001
            raise HTTPException(400, f"No pude actualizar los calendarios: {str(e)[:150]}") from None

    @app.post("/api/v2/setup/telegram/remove")
    def remove_telegram():
        with _LOCK:
            config.save_env({"TELEGRAM_BOT_TOKEN": "", "TELEGRAM_CHAT_ID": ""})
        return {"ok": True, "setup": status()}
