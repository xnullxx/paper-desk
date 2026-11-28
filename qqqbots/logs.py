"""Registro del programa: en la consola y en qqqbots_data/logs/paperdesk.log, que rota solo (5 archivos de 2 MB como
mucho). Las claves y contraseñas nunca se escriben: se cambian por *** antes de guardar cada línea."""
from __future__ import annotations

import logging
import logging.handlers
from collections import deque

from . import config

FMT = "%(asctime)s %(levelname)s %(message)s"


def log_file():
    return config.DATA_DIR / "logs" / "paperdesk.log"


def secrets() -> list[str]:
    vals = [config.ALPACA_SECRET_KEY, config.ALPACA_API_KEY, config.TELEGRAM_BOT_TOKEN, config.SMTP_PASSWORD,
            config.DISCORD_WEBHOOK_URL, config.PANEL_TOKEN, config.FRED_API_KEY]
    return sorted((v for v in vals if v and len(v) >= 6), key=len, reverse=True)


class Redact(logging.Filter):
    """Quita los secretos del mensaje (las claves se pueden cambiar en marcha: se leen en cada línea)."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001
            return True
        clean = msg
        for s in secrets():
            clean = clean.replace(s, "***")
        if clean != msg:
            record.msg, record.args = clean, ()
        return True


def setup(to_file: bool = True, level=logging.INFO) -> None:
    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)
    red = Redact()
    con = logging.StreamHandler()
    con.setFormatter(logging.Formatter(FMT, datefmt="%H:%M:%S"))
    con.addFilter(red)
    root.addHandler(con)
    if to_file:
        try:
            f = log_file()
            f.parent.mkdir(parents=True, exist_ok=True)
            fh = logging.handlers.RotatingFileHandler(f, maxBytes=2_000_000, backupCount=4, encoding="utf-8")
            fh.setFormatter(logging.Formatter(FMT, datefmt="%Y-%m-%d %H:%M:%S"))
            fh.addFilter(red)
            root.addHandler(fh)
        except OSError as e:  # carpeta de solo lectura, disco lleno…: el programa sigue sin archivo
            logging.getLogger("qqqbots").warning("No puedo escribir el registro en archivo: %s", e)


def tail(lines: int = 200) -> list[str]:
    f = log_file()
    if not f.exists():
        return []
    with open(f, encoding="utf-8", errors="replace") as fh:
        out = list(deque(fh, maxlen=max(1, min(lines, 2000))))
    red = secrets()
    clean = []
    for ln in out:
        for s in red:
            ln = ln.replace(s, "***")
        clean.append(ln.rstrip("\n"))
    return clean
