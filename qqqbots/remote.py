"""Abrir el panel desde el móvil u otro ordenador de casa (apagado por defecto).

Con el acceso remoto activado, el panel escucha en la red local (0.0.0.0) y cualquier dispositivo que no sea este
ordenador necesita el código de acceso: lo escribe una vez (o abre el enlace con el código) y queda recordado en una
cookie solo para el panel (HttpOnly, SameSite=Strict, 30 días). Este ordenador entra siempre sin código.

Para usarlo fuera de casa: Tailscale, que además lo cifra (secure.py). Nunca abras el puerto en el router: el tráfico va sin cifrar (http).
"""
from __future__ import annotations

import hmac
import secrets
import socket
import time

from . import config

COOKIE = "pd_access"
LOCAL_IPS = {"127.0.0.1", "::1", "localhost"}
_FAILS: dict[str, list[float]] = {}  # intentos fallidos por IP (10 cada 10 min como mucho)


def bind_host() -> str:
    return "0.0.0.0" if config.REMOTE_ACCESS else config.DASHBOARD_HOST


def is_local(client_ip: str | None) -> bool:
    return (client_ip or "") in LOCAL_IPS or (client_ip or "").startswith("::ffff:127.")


def local_request(request) -> bool:
    """¿La petición es de este ordenador? (lo que llega por Tailscale también viene de 127.0.0.1, pero con otro nombre)."""
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()
    return is_local(request.client.host if request.client else "") and host in LOCAL_IPS


def via_secure(request) -> bool:
    """¿Llega por la dirección https de Tailscale que se activó en Ajustes?"""
    host = (request.headers.get("host") or "").split(":", 1)[0].lower()
    return bool(config.SECURE_HOST) and host == config.SECURE_HOST and is_local(request.client.host if request.client else "")


def who(request) -> str:
    """Para contar intentos fallidos: la IP, o la cuenta de Tailscale si llega por ahí."""
    if via_secure(request):
        return "ts:" + str(request.headers.get("tailscale-user-login") or "")[:80]
    return request.client.host if request.client else ""


def new_token() -> str:
    return secrets.token_urlsafe(18)


def ensure_token() -> str | None:
    """Con el acceso remoto activado por el entorno (Docker) y sin código todavía, crea uno. Devuelve el nuevo."""
    if config.REMOTE_ACCESS and not config.PANEL_TOKEN:
        tok = new_token()
        config.save_env({"PANEL_TOKEN": tok})
        return tok
    return None


def announce() -> None:
    """Enseña el código nuevo en la consola (no en el registro en archivo)."""
    tok = ensure_token()
    if tok:
        print(f"\n  Código de acceso al panel desde otros dispositivos: {tok}\n"
              "  (se ha guardado; lo ves también en Ajustes → Acceso desde el móvil)\n", flush=True)


def token_ok(value: str | None) -> bool:
    tok = config.PANEL_TOKEN
    return bool(tok and value and hmac.compare_digest(value.encode(), tok.encode()))


def throttled(ip: str) -> bool:
    now = time.time()
    _FAILS[ip] = [t for t in _FAILS.get(ip, []) if now - t < 600]
    return len(_FAILS[ip]) >= 10


def failed(ip: str) -> None:
    _FAILS.setdefault(ip, []).append(time.time())


def lan_ips() -> list[str]:
    """IP de este ordenador en la red de casa (la que usaría para salir a internet), sin enviar nada."""
    out = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        out.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if ip not in out and not ip.startswith("127."):
                out.append(ip)
    except OSError:
        pass
    return out


LOGIN_HTML = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Paper Desk · acceso</title>
<style>body{font-family:'Segoe UI',system-ui,sans-serif;background:#12110f;color:#efece5;display:grid;place-items:center;min-height:100vh;margin:0}
form{padding:24px;border-top:2px solid #e3a63b;width:min(340px,90vw)}
h1{font-size:18px;margin:0 0 6px}p{color:#a39d90;font-size:13px;margin:0 0 16px}
input{width:100%;box-sizing:border-box;padding:10px;border-radius:4px;border:1px solid #4a453c;background:#12110f;color:#efece5;font-size:15px}
button{margin-top:12px;width:100%;padding:10px;border:0;border-radius:4px;background:#efece5;color:#12110f;font-weight:600;font-size:15px}
.err{color:#ec7168;font-size:13px;margin-top:10px}</style></head><body>
<form method="post" action="/login"><h1>Paper Desk</h1><p>Escribe el código de acceso. Lo ves en el ordenador donde corre el
programa: Ajustes → Acceso desde el móvil.</p><input name="t" type="password" autocomplete="current-password" autofocus
placeholder="Código de acceso"><button>Entrar</button>__ERR__</form></body></html>"""


def login_page(error: str = "") -> str:
    return LOGIN_HTML.replace("__ERR__", f'<div class="err">{error}</div>' if error else "")
