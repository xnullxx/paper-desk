"""Avisos y comandos por Telegram.

Los mensajes se envían desde un hilo aparte para no frenar a los bots; si Telegram falla, se reintenta.
"""
from __future__ import annotations

import html
import queue
import threading
import time
from datetime import datetime

import requests

from . import config

API = "https://api.telegram.org/bot{token}/{method}"


def _call(method: str, token: str, **params) -> dict:
    r = requests.post(API.format(token=token, method=method), json=params, timeout=15)
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("description", "Telegram error"))
    return data


def _redact(text: str, token: str) -> str:
    """Los errores de red llevan la URL con el token dentro: nunca se muestran tal cual."""
    return text.replace(token, "***") if token else text


class Telegram:
    def __init__(self, token: str | None = None, chat_id: str | None = None, prefix: str = "", store=None,
                 silent: bool = False):
        self._token, self._chat_id = token, chat_id  # None = los del .env, que se pueden cambiar desde el panel
        self.prefix = prefix
        self.store = store
        self.silent = silent  # True: llegan sin sonido ni vibración
        self.q: queue.Queue[str] = queue.Queue()
        self.last_ok: float | None = None      # último envío correcto (time.time())
        self.last_error: str | None = None     # último error, None si el último envío fue bien
        self._t = threading.Thread(target=self._worker, daemon=True)
        self._t.start()

    @property
    def token(self) -> str:
        return self._token if self._token is not None else config.TELEGRAM_BOT_TOKEN

    @property
    def chat_id(self) -> str:
        return self._chat_id if self._chat_id is not None else config.TELEGRAM_CHAT_ID

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    def send(self, text: str) -> None:
        from .notify_en import out
        text = out(f"{self.prefix}{text}")
        if self.store:
            self.store.event("telegram", "telegram", text)
        if self.enabled:
            self.q.put(text)
        from .alerts import FORWARD
        FORWARD.forward(text)  # Discord y correo, si están conectados

    def flush(self, timeout: float = 30) -> None:
        end = time.time() + timeout
        while not self.q.empty() and time.time() < end:
            time.sleep(0.2)
        time.sleep(0.5)

    def _worker(self) -> None:
        while True:
            text = self.q.get()
            for attempt in range(5):
                try:
                    _call("sendMessage", self.token, chat_id=self.chat_id, text=text,
                          parse_mode="HTML", disable_web_page_preview=True, disable_notification=self.silent)
                    self.last_ok, self.last_error = time.time(), None
                    break
                except Exception as e:  # noqa: BLE001
                    self.last_error = _redact(str(e), self.token)[:200]
                    wait = 2 ** attempt
                    if "retry after" in str(e).lower():
                        wait = 5
                    time.sleep(wait)
            time.sleep(0.05)  # límite de Telegram: ~30 mensajes/s


# ----------------------------------------------------------------------------- formato de los mensajes

DAYS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
REASONS = {"End of day": "cierre del día", "Stop loss": "stop de pérdida", "Emergency stop": "stop de pérdida",
           "Take profit": "objetivo de ganancia", "Trailing stop": "stop que sigue al precio", "Time limit": "tiempo máximo",
           "Back in zone": "volvió a la zona", "VWAP cross": "cruzó el VWAP", "Reverse": "se dio la vuelta",
           "Rule exit": "regla de cierre", "Manual close": "cierre manual", "Signal": "señal de TradingView",
           "Breakeven stop": "stop a precio de compra", "Partial take profit": "venta parcial con ganancia"}


COMMAND_RESULTS = {"no open position": "no tenía ninguna posición abierta", "closed": "vendido",
                   "market closed: nothing could be sent": "el mercado está cerrado: no se ha podido vender nada",
                   "sell failed, retrying": "la venta no ha entrado: míralo en Alpaca"}


def fmt_time(t: datetime) -> str:
    t = t.astimezone(config.ET)
    return f"{DAYS[t.weekday()]} {t.day}/{t.month} · {t.strftime('%H:%M:%S')} (Nueva York)"


def money(x: float) -> str:
    return f"{'+' if x >= 0 else '-'}${abs(x):,.2f}" if abs(x) < 100 else f"{'+' if x >= 0 else '-'}${abs(x):,.0f}"


def fmt_qty(q) -> str:
    q = float(q or 0)
    return f"{q:g}" if q.is_integer() else f"{q:.4f}".rstrip("0")


def fmt_held(sec: float) -> str:
    sec = int(sec or 0)
    h, m = divmod(sec // 60, 60)
    return f"{h} h {m} min" if h else f"{m} min"


def msg_bought(tr: dict, t: datetime) -> str:
    bet = "sube" if tr["side"] == "CALL" else "baja"
    if tr.get("kind") == "virtual":
        return (f"📣 <b>SEÑAL · compraría</b> {fmt_qty(tr['qty'])} {html.escape(tr['contract'])} a ~${tr['buy_price']:.2f}\n"
                f"Apuesta a que el índice {bet} · {fmt_time(t)}\n<i>{html.escape(tr['bot'])} · modo solo avisar: "
                "no se ha enviado ninguna orden</i>")
    return (f"🟢 <b>COMPRA</b> {fmt_qty(tr['qty'])} {html.escape(tr['contract'])} a ${tr['buy_price']:.2f} "
            f"(${tr['qty'] * tr['buy_price']:,.2f})\n"
            f"Apuesta a que el índice {bet} · {fmt_time(t)}\n<i>{html.escape(tr['bot'])}</i>")


def msg_sold(tr: dict, t: datetime) -> str:
    if tr.get("kind") == "virtual":
        return (f"📣 <b>SEÑAL · vendería</b> {html.escape(tr['contract'])} a ~${tr['sell_price']:.2f} "
                f"({tr['pnl_pct'] * 100:+.1f} %, virtual {money(tr['pnl'])}) · {fmt_time(t)}\n"
                f"<i>{html.escape(tr['bot'])} · {html.escape(REASONS.get(tr['exit_reason'], tr['exit_reason']))} · "
                "modo solo avisar</i>")
    return (f"🔴 <b>VENTA</b> {fmt_qty(tr['qty'])} {html.escape(tr['contract'])} a ${tr['sell_price']:.2f}\n"
            f"<b>{money(tr['pnl'])}</b> ({tr['pnl_pct'] * 100:+.1f} %) · {fmt_time(t)}\n"
            f"<i>{html.escape(tr['bot'])} · {html.escape(REASONS.get(tr['exit_reason'], tr['exit_reason']))} · "
            f"{fmt_held(tr['held_s'])} dentro</i>")


# ----------------------------------------------------------------------------- comandos desde el móvil

COMMANDS = [
    ("estado", "Cómo va cada bot hoy"),
    ("pausa", "Ningún bot abre operaciones nuevas"),
    ("reanudar", "Los bots vuelven a abrir operaciones"),
    ("cerrar", "Vender ya todo lo abierto y pausar (pide confirmación)"),
    ("ayuda", "Lista de comandos"),
]


def status_text(bots: list[tuple[str, object]]) -> str:
    """bots: [(nombre, base)] de los bots en marcha."""
    lines, total = ["🤖 <b>Tus bots</b>"], 0.0
    today = datetime.now(config.ET).date().isoformat()
    for name, store in bots:
        ds = store.get_desk()
        tr = [t for t in store.trades() if t["bot"] == name and (t["kind"] == "virtual") == ds.signals_only]
        done = sum(t["pnl"] or 0 for t in tr if t["status"] == "closed")
        day = sum(t["pnl"] or 0 for t in tr if t["status"] == "closed" and t["day"] == today)
        st = store.statuses().get(name, {}) or {}
        pos = st.get("position")
        unreal = (pos or {}).get("unreal") or 0.0
        total += day + unreal
        cap = ds.capital + done if ds.compound else ds.capital
        line = (f"\n<b>{html.escape(name)}</b>{' ⏸ en pausa' if ds.paused else ''}\n"
                f"   capital ${cap:,.2f} · hoy {money(day + unreal)}")
        if pos:
            line += (f"\n   tiene {fmt_qty(pos['qty'])} {html.escape(pos['contract'])} desde ${pos['entry']:.2f} "
                     f"({money(unreal)}, {pos.get('gain_pct', 0) * 100:+.1f} %)")
        lines.append(line)
    lines.append(f"\n<b>Hoy en total: {money(total)}</b>")
    return "\n".join(lines)


class CommandListener(threading.Thread):
    """Lee los comandos del chat configurado (/estado, /pausa, /reanudar, /cerrar, /ayuda).
    Solo obedece al TELEGRAM_CHAT_ID guardado (panel o .env); los mensajes de cualquier otro chat se ignoran.
    `bots_fn()` devuelve [(nombre, base)] de los bots en marcha; cerrar deja una orden que ejecuta el bucle."""

    def __init__(self, notifier: "Telegram", bots_fn):
        super().__init__(daemon=True, name="tg-commands")
        self.tg = notifier
        self.bots_fn = bots_fn
        self._lang = None

    # el bot y el chat pueden cambiar desde el panel: se leen en cada vuelta
    @property
    def token(self) -> str:
        return self.tg.token

    @property
    def chat_id(self) -> str:
        return str(self.tg.chat_id or "")

    def run(self) -> None:
        offset, active = None, None
        while True:
            if not (self.token and self.chat_id):  # sin conectar todavía: espera
                active = None
                time.sleep(3)
                continue
            try:
                if active != (self.token, self.chat_id) or self._lang != config.NOTIFY_LANG:
                    if active != (self.token, self.chat_id):
                        offset = None
                    active = (self.token, self.chat_id)
                    from .notify_en import COMMANDS as EN
                    from .notify_en import english
                    self._lang = config.NOTIFY_LANG
                    _call("setMyCommands", self.token, commands=[{"command": c, "description": d} for c, d in (EN if english() else COMMANDS)])
                if offset is None:  # descarta lo escrito antes de arrancar (no repetir un /cerrar viejo)
                    res = _call("getUpdates", self.token, offset=-1)["result"]
                    offset = res[-1]["update_id"] + 1 if res else 0
                r = requests.post(API.format(token=self.token, method="getUpdates"),
                                  json={"offset": offset, "timeout": 10, "allowed_updates": ["message"]}, timeout=25)
                for u in r.json().get("result", []):
                    offset = u["update_id"] + 1
                    msg = u.get("message") or {}
                    if str(msg.get("chat", {}).get("id")) != self.chat_id:
                        continue
                    text = (msg.get("text") or "").strip()
                    if text.startswith("/"):
                        try:
                            self.handle(text)
                        except Exception as e:  # noqa: BLE001  un comando fallido no debe tumbar el lector
                            import logging
                            logging.getLogger("qqqbots").warning("Telegram: no pude atender %s: %s", text,
                                                                 _redact(str(e), self.token))
            except Exception:  # noqa: BLE001
                time.sleep(10)

    def handle(self, text: str) -> None:
        parts = text.split()
        from .notify_en import ALIASES
        cmd = parts[0][1:].split("@")[0].lower()
        cmd = ALIASES.get(cmd, cmd)  # /status, /pause… valen siempre
        bots = self.bots_fn()
        if cmd == "estado":
            reply = status_text(bots)
        elif cmd == "pausa":
            for name, store in bots:
                store.update_desk({"paused": True})
                store.event("desk", "cmd", "pausa (telegram)")
            reply = "⏸ <b>En pausa.</b> Ningún bot abre operaciones nuevas; las abiertas siguen con sus stops. /reanudar para volver."
        elif cmd == "reanudar":
            for name, store in bots:
                store.update_desk({"paused": False})
                store.event("desk", "cmd", "reanudar (telegram)")
            reply = "▶️ <b>Reanudado.</b> Los bots pueden volver a abrir operaciones."
        elif cmd == "cerrar":
            if len(parts) > 1 and parts[1].lower() in ("si", "sí", "yes"):
                for name, store in bots:
                    store.update_desk({"paused": True})
                    store.push_command("flatten", src="telegram")
                reply = ("🧯 Bots en pausa. Pido vender lo abierto: cada bot te dirá ahora cómo ha quedado. "
                         "/reanudar para volver a operar.")
            else:
                reply = "¿Seguro? Esto vende ya todo lo abierto y pausa los bots. Para confirmarlo escribe: <b>/cerrar si</b>"
        elif cmd in ("ayuda", "start", "help", "menu"):
            reply = "\n".join(f"/{c} · {d}" for c, d in COMMANDS)
        else:
            reply = f"No conozco /{html.escape(cmd)}. Prueba /ayuda"
        self.tg.send(reply)


# ----------------------------------------------------------------------------- configuración del chat

def setup_chat(write_env: bool = True) -> str | None:
    """Busca el chat de quien haya pulsado Start en el bot y guarda TELEGRAM_CHAT_ID en .env."""
    token = config.TELEGRAM_BOT_TOKEN
    if not token:
        print("Falta TELEGRAM_BOT_TOKEN en .env")
        return None
    me = _call("getMe", token)["result"]
    print(f"Bot: @{me['username']} ({me['first_name']})")
    ups = _call("getUpdates", token)["result"]
    chats = {}
    for u in ups:
        msg = u.get("message") or u.get("channel_post") or u.get("my_chat_member") or {}
        chat = msg.get("chat")
        if chat:
            chats[str(chat["id"])] = chat.get("title") or chat.get("username") or chat.get("first_name") or ""
    if not chats:
        print(f"No hay mensajes todavía. Abre https://t.me/{me['username']} en Telegram, pulsa Start "
              f"(o escríbele cualquier cosa) y vuelve a ejecutar este comando.")
        return None
    chat_id, name = list(chats.items())[-1]
    print(f"Chat encontrado: {name} ({chat_id})")
    if write_env:
        config.save_env({"TELEGRAM_CHAT_ID": chat_id})
        print("Guardado en .env")
    _call("sendMessage", token, chat_id=chat_id, parse_mode="HTML",
          text="✅ <b>Paper Desk</b> conectado. Aquí llegarán las operaciones y el resumen diario.")
    return chat_id
