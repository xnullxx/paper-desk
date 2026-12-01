"""Configuración: secretos (.env), carpeta de datos y ajustes comunes de los bots."""
from __future__ import annotations

import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = Path(os.environ.get("QQQBOTS_ENV_FILE") or ROOT / ".env")  # otro archivo para demos o pruebas
load_dotenv(ENV_FILE)

DATA_DIR = Path(os.environ.get("QQQBOTS_DATA_DIR") or ROOT / "qqqbots_data")  # otra carpeta para demos o pruebas
DATA_DIR.mkdir(exist_ok=True)
# Tus estrategias (bots, parámetros, plantillas): solo en este ordenador, nunca en el repositorio público.
# Si no existe, se usa el ejemplo de qqqbots/ejemplos/.
PRIVATE_DIR = Path(os.environ.get("QQQBOTS_PRIVATE_DIR") or ROOT / "privado")

ET = ZoneInfo("America/New_York")


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


ALPACA_API_KEY = env("ALPACA_API_KEY")
ALPACA_SECRET_KEY = env("ALPACA_SECRET_KEY")
ALPACA_PAPER = env("ALPACA_PAPER", "true").lower() != "false"
ALPACA_DATA_FEED = env("ALPACA_DATA_FEED", "iex")
TELEGRAM_BOT_TOKEN = env("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = env("TELEGRAM_CHAT_ID")
FRED_API_KEY = env("FRED_API_KEY")  # opcional: calendario oficial del IPC y del empleo
# opcionales, desde el panel: avisos por Discord y por correo, y acceso desde el móvil
OPTIONAL_KEYS = ("FRED_API_KEY", "DISCORD_WEBHOOK_URL", "SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD",
                 "ALERT_EMAIL_TO", "PANEL_TOKEN", "NTFY_TOPIC", "NTFY_SERVER", "BROKER", "TRADIER_TOKEN", "TRADIER_ACCOUNT", "SECURE_HOST")
DISCORD_WEBHOOK_URL = env("DISCORD_WEBHOOK_URL")
SMTP_HOST = env("SMTP_HOST")
SMTP_PORT = env("SMTP_PORT")
SMTP_USER = env("SMTP_USER")
SMTP_PASSWORD = env("SMTP_PASSWORD")
ALERT_EMAIL_TO = env("ALERT_EMAIL_TO")
NTFY_TOPIC = env("NTFY_TOPIC")               # avisos push al móvil con ntfy (el canal es como una contraseña)
NTFY_SERVER = env("NTFY_SERVER")             # otro servidor ntfy (vacío = ntfy.sh)
BROKER = env("BROKER")                       # dónde van las órdenes: vacío = Alpaca paper, "local" o "tradier" (brokers.py)
TRADIER_TOKEN = env("TRADIER_TOKEN")         # solo de la cuenta de pruebas (sandbox)
TRADIER_ACCOUNT = env("TRADIER_ACCOUNT")
SECURE_HOST = env("SECURE_HOST")             # nombre https de Tailscale por el que se acepta el panel (secure.py)
NOTIFY_LANG = env("NOTIFY_LANG", "es")       # idioma de los avisos e informes: es / en
PANEL_TOKEN = env("PANEL_TOKEN")             # código para entrar desde otros dispositivos
REMOTE_ACCESS = env("REMOTE_ACCESS") == "1"  # escuchar en la red de casa (apagado por defecto)
DEMO = env("QQQBOTS_DEMO") == "1"            # modo demo: mercado inventado, sin cuentas ni claves (demo.py)
DASHBOARD_HOST = env("DASHBOARD_HOST", "127.0.0.1")
DASHBOARD_PORT = int(env("DASHBOARD_PORT", "8050"))

# Claves que se pueden poner desde el panel (Ajustes → Conexiones). VERSION sube con cada cambio: el programa en
# marcha la vigila y vuelve a conectar con las claves nuevas sin reiniciar.
PANEL_KEYS = ("ALPACA_API_KEY", "ALPACA_SECRET_KEY", "ALPACA_PAPER", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
              "REMOTE_ACCESS", "NOTIFY_LANG") + OPTIONAL_KEYS
VERSION = 0


def has_alpaca() -> bool:
    return bool(ALPACA_API_KEY and ALPACA_SECRET_KEY)


def save_env(values: dict[str, str]) -> None:
    """Escribe (o borra, con "") claves en .env sin tocar las demás líneas, y las aplica ya en este proceso."""
    import tempfile

    bad = set(values) - set(PANEL_KEYS)
    if bad:
        raise ValueError(f"claves no permitidas: {sorted(bad)}")
    for k, v in values.items():
        if any(c in str(v) for c in "\r\n\0"):
            raise ValueError(f"valor no válido para {k}")
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    out, seen = [], set()
    for ln in lines:
        name = ln.split("=", 1)[0].strip() if "=" in ln and not ln.lstrip().startswith("#") else None
        if name in values:
            seen.add(name)
            if values[name] != "":
                out.append(f"{name}={values[name]}")
        else:
            out.append(ln)
    out += [f"{k}={v}" for k, v in values.items() if k not in seen and v != ""]
    fd, tmp = tempfile.mkstemp(dir=ENV_FILE.parent, prefix=".env.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    os.replace(tmp, ENV_FILE)
    for k, v in values.items():
        if v == "":
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    reload()


def reload() -> None:
    """Vuelve a leer las claves del entorno (tras save_env)."""
    global ALPACA_API_KEY, ALPACA_SECRET_KEY, ALPACA_PAPER, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, REMOTE_ACCESS, VERSION, NOTIFY_LANG
    ALPACA_API_KEY = env("ALPACA_API_KEY")
    ALPACA_SECRET_KEY = env("ALPACA_SECRET_KEY")
    ALPACA_PAPER = env("ALPACA_PAPER", "true").lower() != "false"
    TELEGRAM_BOT_TOKEN = env("TELEGRAM_BOT_TOKEN")
    TELEGRAM_CHAT_ID = env("TELEGRAM_CHAT_ID")
    for k in OPTIONAL_KEYS:
        globals()[k] = env(k)
    REMOTE_ACCESS = env("REMOTE_ACCESS") == "1"
    NOTIFY_LANG = env("NOTIFY_LANG", "es")
    VERSION += 1

# ----------------------------------------------------------------------------- órdenes con fracciones de ETF
SHARES_MIN_ORDER = 1.0      # Alpaca: mínimo 1 $ por orden fraccionada
SHARES_FRACTION = 4         # decimales de las fracciones (0,0412 acciones)
CRYPTO_FEE = 0.0025         # cripto en Alpaca: comisión (taker, nivel 1) que se descuenta en cada compra y venta


def is_crypto(sym: str | None) -> bool:
    """Las criptomonedas de Alpaca van con barra: BTC/USD. Se operan solo en el horario de la bolsa de EE. UU."""
    return bool(sym) and "/" in sym


def file_sym(sym: str) -> str:
    """Nombre de archivo seguro para un símbolo (BTC/USD -> BTC-USD)."""
    return sym.replace("/", "-")
ENTRY_STEPS = (0.0, 0.34, 0.67, 1.0)  # compra paciente: precio medio y, por pasos, hasta el ask
ENTRY_STEP_WAIT = 2.5       # segundos por paso; si nada entra, no se opera

# ----------------------------------------------------------------------------- vigilancia (solo en vivo)
WATCHDOG_BAR_LAG_MIN = 3     # aviso si pasan más de 3 min sin velas nuevas con el mercado abierto
WATCHDOG_ERRORS = 3          # aviso tras 3 errores seguidos en el bucle
RECONCILE_EVERY_S = 300      # cada 5 min compara las posiciones de Alpaca con las de los bots


@dataclass
class DeskSettings:
    """Ajustes de cada bot que se cambian desde el panel o Telegram (se guardan en su base)."""
    paused: bool = False             # en pausa: no abre operaciones nuevas (las abiertas se siguen gestionando)
    capital: float = 100.0           # capital inicial
    compound: bool = True            # capital del día = inicial + todo lo ganado o perdido hasta ayer
    signals_only: bool = False       # solo avisar: decide igual pero no envía órdenes (operaciones virtuales)
    max_loss_day: float = 0.0        # límites de pérdida de este bot (0 = sin límite): al llegar, vende y se pausa
    max_loss_week: float = 0.0
    max_loss_month: float = 0.0

    @classmethod
    def from_dict(cls, d: dict) -> "DeskSettings":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})

    def to_dict(self) -> dict:
        return asdict(self)
