"""Más sitios donde recibir los avisos, además de Telegram: un canal de Discord (webhook) y el correo (SMTP).

- Discord recibe lo mismo que Telegram (compras, ventas, resúmenes, avisos).
- El correo solo lo importante, para no llenar la bandeja: avisos de problemas (⚠️) e informes semanales y mensuales.

Se envía desde un hilo aparte, con reintentos; un fallo nunca frena a los bots. Los datos (webhook, servidor de correo,
contraseña) se ponen en Ajustes → Conexiones y se guardan en el .env de este ordenador.
"""
from __future__ import annotations

import html
import logging
import queue
import re
import threading
import time

from . import config

log = logging.getLogger("qqqbots")
DISCORD_RE = re.compile(r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d{5,30}/[A-Za-z0-9_-]{20,120}")
EMAIL_RE = re.compile(r"[^@\s]{1,64}@[^@\s]{1,255}\.[A-Za-z]{2,24}")
IMPORTANT = ("⚠️", "🚨", "📅")  # avisos y informes: también por correo


def to_text(s: str, markdown: bool = False) -> str:
    """El HTML de los mensajes de Telegram, en texto (o en el Markdown de Discord)."""
    if markdown:
        s = re.sub(r"</?b>", "**", s)
        s = re.sub(r"</?i>", "*", s)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s)


def discord_send(url: str, text: str, post=None) -> None:
    post = post or _post
    r = post(url, {"content": to_text(text, markdown=True)[:1990], "allowed_mentions": {"parse": []}})
    if r is not None and getattr(r, "status_code", 204) >= 300:
        raise RuntimeError(f"Discord respondió {r.status_code}")


def _post(url, payload):
    import requests
    return requests.post(url, json=payload, timeout=15)


def email_send(subject: str, text: str, smtp=None) -> None:
    """Envía un correo con la cuenta configurada (STARTTLS en el 587, SSL en el 465)."""
    import smtplib
    from email.message import EmailMessage

    host, port = config.SMTP_HOST, int(config.SMTP_PORT or 587)
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, config.SMTP_USER, config.ALERT_EMAIL_TO
    msg.set_content(to_text(text))
    factory = smtp or (smtplib.SMTP_SSL if port == 465 else smtplib.SMTP)
    with factory(host, port, timeout=20) as s:
        if port != 465 and hasattr(s, "starttls"):
            s.starttls()
        if config.SMTP_USER:
            s.login(config.SMTP_USER, config.SMTP_PASSWORD)
        s.send_message(msg)


NTFY_DEFAULT = "https://ntfy.sh"


def push_send(text: str, server: str | None = None, topic: str | None = None, post=None) -> None:
    """Aviso push con ntfy. El título es la primera línea; lo importante llega con prioridad alta."""
    lines = to_text(text).strip().split("\n", 1)
    msg = {"topic": topic or config.NTFY_TOPIC, "title": f"Paper Desk · {lines[0][:120]}" if len(lines) > 1 else "Paper Desk",
           "message": (lines[1] if len(lines) > 1 else lines[0])[:3500], "priority": 4 if text.lstrip().startswith(("⚠️", "🚨")) else 3}
    r = (post or _post)((server or config.NTFY_SERVER or NTFY_DEFAULT) + "/", msg)
    if r is not None and getattr(r, "status_code", 200) >= 300:
        raise RuntimeError(f"ntfy respondió {r.status_code}")


def email_ready() -> bool:
    return bool(config.SMTP_HOST and config.SMTP_USER and config.SMTP_PASSWORD and config.ALERT_EMAIL_TO)


def subject_of(text: str) -> str:
    first = to_text(text).strip().splitlines()[0] if text.strip() else "Aviso"
    return f"Paper Desk · {first[:90]}"


class Forwarder:
    def __init__(self):
        self.q: queue.Queue = queue.Queue(maxsize=500)
        self.last_error: dict = {}
        self._t: threading.Thread | None = None

    def forward(self, text: str) -> None:
        if not (config.DISCORD_WEBHOOK_URL or config.NTFY_TOPIC or email_ready()):
            return
        if self._t is None:
            self._t = threading.Thread(target=self._worker, daemon=True, name="alerts")
            self._t.start()
        try:
            self.q.put_nowait(text)
        except queue.Full:  # Discord caído durante mucho rato: no se acumula memoria sin fin
            pass

    def _worker(self) -> None:
        while True:
            text = self.q.get()
            jobs = []
            if config.DISCORD_WEBHOOK_URL:
                jobs.append(("discord", lambda: discord_send(config.DISCORD_WEBHOOK_URL, text)))
            if config.NTFY_TOPIC:
                jobs.append(("push", lambda: push_send(text)))
            if email_ready() and text.lstrip().startswith(IMPORTANT):
                jobs.append(("email", lambda: email_send(subject_of(text), text)))
            for name, job in jobs:
                for attempt in range(3):
                    try:
                        job()
                        self.last_error.pop(name, None)
                        break
                    except Exception as e:  # noqa: BLE001
                        self.last_error[name] = _redact(str(e))[:160]
                        time.sleep(2 ** attempt * 2)
                time.sleep(0.6)  # límite de Discord: ~5 mensajes cada 2 s


def _redact(s: str) -> str:
    for secret in (config.DISCORD_WEBHOOK_URL, config.SMTP_PASSWORD, config.NTFY_TOPIC):
        if secret:
            s = s.replace(secret, "***")
    return s


FORWARD = Forwarder()
