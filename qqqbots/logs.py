"""Registro del programa: en la consola y en qqqbots_data/logs/paperdesk.log, que rota solo (5 archivos de 2 MB como
mucho). El supervisor y el panel suelto tienen su propio archivo (supervisor.log, panel.log): en Windows un archivo
abierto por dos procesos no se puede rotar y se perderían líneas. Las claves y contraseñas nunca se escriben: se
cambian por *** antes de guardar cada línea."""
from __future__ import annotations

import logging
import logging.handlers
from collections import deque

from . import config

FMT = "%(asctime)s %(levelname)s %(message)s"


NAMES = {"run": "paperdesk", "supervise": "supervisor", "dashboard": "panel"}


def log_file(cmd: str = "run"):
    return config.DATA_DIR / "logs" / f"{NAMES[cmd]}.log"


def secrets() -> list[str]:
    vals = [config.ALPACA_SECRET_KEY, config.ALPACA_API_KEY, config.TELEGRAM_BOT_TOKEN, config.SMTP_PASSWORD,
            config.DISCORD_WEBHOOK_URL, config.PANEL_TOKEN, config.FRED_API_KEY, config.NTFY_TOPIC, config.TRADIER_TOKEN]
    return sorted((v for v in vals if v and len(v) >= 6), key=len, reverse=True)


class Redact(logging.Formatter):
    """Quita los secretos del texto final de cada línea, también de las trazas de error (las claves se pueden cambiar
    en marcha: se leen en cada línea)."""

    def format(self, record: logging.LogRecord) -> str:
        out = super().format(record)
        for x in secrets():
            out = out.replace(x, "***")
        return out


class FileLog(logging.handlers.RotatingFileHandler):
    """Como el normal, pero si el archivo deja de responder (disco o unidad en la nube) lo vuelve a abrir, y si no se puede
    sigue sin él: nunca llena la consola de errores."""

    def emit(self, record: logging.LogRecord) -> None:
        for attempt in (0, 1):
            try:
                if self.shouldRollover(record):
                    self.doRollover()
                logging.FileHandler.emit(self, record) if self.stream is None else self._write(record)
                return
            except (OSError, ValueError):
                try:
                    if self.stream:
                        self.stream.close()
                except (OSError, ValueError):
                    pass
                self.stream = None
                if attempt == 0:
                    try:
                        self.stream = self._open()
                    except OSError:
                        return

    def _write(self, record: logging.LogRecord) -> None:
        self.stream.write(self.format(record) + self.terminator)
        self.stream.flush()


def setup(cmd: str | None = "run", level=logging.INFO) -> None:
    """`cmd`: orden que se ejecuta; las que no están en NAMES (backup, check…) solo escriben en la consola."""
    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)
    con = logging.StreamHandler()
    con.setFormatter(Redact(FMT, datefmt="%H:%M:%S"))
    root.addHandler(con)
    if cmd in NAMES:
        try:
            f = log_file(cmd)
            f.parent.mkdir(parents=True, exist_ok=True)
            fh = FileLog(f, maxBytes=2_000_000, backupCount=4, encoding="utf-8")
            fh.setFormatter(Redact(FMT, datefmt="%Y-%m-%d %H:%M:%S"))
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
