"""Funcionamiento autónomo.

- `python -m qqqbots supervise`: arranca el programa (run) y lo vigila. Si se cierra por un error o se queda colgado
  (la salud del programa no se actualiza en 3 minutos), avisa por Telegram y lo vuelve a arrancar, esperando cada vez
  un poco más (5 s, 15 s, 1 min… hasta 5 min).
- `python -m qqqbots autostart on|off|status`: arranque automático al iniciar sesión en Windows (un acceso en la
  carpeta Inicio del usuario que lanza el supervisor minimizado). No cambia nada más del sistema.
- Mientras el mercado está abierto, el programa pide a Windows que no suspenda el ordenador (keep_awake).
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import config, updater  # updater ya cargado: si la versión nueva está rota, quien deshace es este
from .backup import RESTART_CODE

log = logging.getLogger("qqqbots")
BACKOFF = [5, 15, 60, 120, 300]
HANG_S = 180


# ============================================================================= que Windows no suspenda el PC

_ES_CONTINUOUS, _ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
_awake = False


def keep_awake(on: bool) -> None:
    """Solo afecta a este programa: Windows no se suspende mientras esté pedido (la pantalla sí puede apagarse)."""
    global _awake
    if on == _awake or os.name != "nt":
        return
    try:
        import ctypes
        flags = _ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED if on else 0)
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
        _awake = on
    except Exception as e:  # noqa: BLE001
        log.warning("No pude pedir a Windows que no se suspenda: %s", e)


# ============================================================================= supervisor

def _health_age() -> float | None:
    """Segundos desde la última señal de vida del programa (base "system"), o None si no hay."""
    try:
        from .store import Store
        h = json.loads(Store("system").get_meta("health") or "null")
        if not h or not h.get("updated"):
            return None
        return (datetime.now(config.ET) - datetime.fromisoformat(h["updated"])).total_seconds()
    except Exception:  # noqa: BLE001
        return None


def _notify(text: str) -> None:
    try:
        from .notify_en import out
        from .telegram import _call
        text = out(text)
        if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
            _call("sendMessage", config.TELEGRAM_BOT_TOKEN, chat_id=config.TELEGRAM_CHAT_ID, text=text)
    except Exception as e:  # noqa: BLE001
        log.warning("Aviso de Telegram no enviado: %s", e)


class Stop(Exception):
    """Alguien ha pedido cerrar el programa (qqq.cmd stop) mientras estaba parado."""


def stop_file() -> Path:
    return config.DATA_DIR / "parar.txt"


def _nap(seconds: float) -> None:
    """Espera, mirando cada 2 s si hay que cerrarse."""
    end = time.monotonic() + seconds
    while True:
        if stop_file().exists():
            raise Stop
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(2.0, left))


def supervise(*a, **k) -> int:
    stop_file().unlink(missing_ok=True)
    try:
        return _supervise(*a, **k)
    except Stop:
        log.info("Supervisor: cierre pedido")
        return 0
    finally:
        stop_file().unlink(missing_ok=True)  # así quien pidió cerrar sabe que ya está


def _supervise(cmd: list[str] | None = None, max_restarts: int | None = None, sleep=_nap, popen=subprocess.Popen,
              health_age=_health_age, notify=_notify) -> int:
    """Lanza el programa y lo relanza si se cae o se cuelga. Devuelve el número de reinicios hechos."""
    cmd = cmd or [sys.executable, "-m", "qqqbots", "run"]
    restarts, fails = 0, 0
    while True:
        try:
            updater.pre_start(notify=notify)
        except Exception:  # noqa: BLE001
            log.exception("Supervisor: no pude terminar la actualización")
        started = time.monotonic()
        log.info("Supervisor: arranco el programa (%s)", " ".join(cmd[-2:]))
        proc = popen(cmd, env={**os.environ, "QQQBOTS_SUPERVISED": "1"})
        reason = None
        try:
            while True:
                code = proc.poll()
                if code is not None:
                    if code == 0:
                        log.info("Supervisor: el programa terminó normalmente")
                        return restarts
                    if code == RESTART_CODE:
                        break  # reinicio pedido desde el panel: no es un fallo
                    reason = f"se cerró con un error (código {code})"
                    break
                age = health_age()
                if age is not None and age > HANG_S and time.monotonic() - started > HANG_S:
                    reason = f"no da señales de vida desde hace {int(age // 60)} min"
                    proc.kill()
                    break
                sleep(10)
        except Stop:
            try:
                proc.wait(10)  # al cerrar desde el panel o con «stop» ya se está cerrando él solo
            except Exception:  # noqa: BLE001
                proc.terminate()
            raise
        except KeyboardInterrupt:
            proc.terminate()
            raise
        if reason is None:
            log.info("Supervisor: reinicio pedido desde el panel")
            sleep(1)
            continue
        try:
            if updater.crashed(time.monotonic() - started, notify=notify):
                continue  # ha vuelto a la versión anterior: se arranca ya
        except Exception:  # noqa: BLE001
            log.exception("Supervisor: no pude deshacer la actualización")
        fails = fails + 1 if time.monotonic() - started < 600 else 1  # más de 10 min funcionando: se reinicia la espera
        wait = BACKOFF[min(fails, len(BACKOFF)) - 1]
        if updater.state().get("state") == "prueba":
            wait = min(wait, 5)  # recién actualizado: cuanto antes se sepa si hay que volver atrás, mejor
        restarts += 1
        log.error("Supervisor: el programa %s; lo vuelvo a arrancar en %d s", reason, wait)
        notify(f"⚠️ Paper Desk {reason}. Lo vuelvo a arrancar en {wait} s (reinicio nº {restarts}).")
        if max_restarts is not None and restarts >= max_restarts:
            return restarts
        sleep(wait)


# ============================================================================= arranque automático al iniciar sesión

def _startup_dir() -> Path:
    return Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _startup_file(startup: Path | None = None) -> Path:
    return (startup or _startup_dir()) / "Paper Desk.cmd"


def autostart(action: str, startup: Path | None = None) -> dict:
    """on / off / status. Crea o borra 'Paper Desk.cmd' en la carpeta Inicio del usuario."""
    f = _startup_file(startup)
    if action == "on":
        if os.name != "nt" and startup is None:
            return {"on": False, "error": "El arranque automático solo está disponible en Windows."}
        root = config.ROOT
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("@echo off\r\nrem Arranca Paper Desk (bots en vivo con supervisor) al iniciar sesión.\r\n"
                     f'cd /d "{root}"\r\nstart "Paper Desk" /min "{root / "qqq.cmd"}" supervise\r\n', encoding="utf-8")
        return {"on": True, "file": str(f)}
    if action == "off":
        if f.exists():
            f.unlink()
        return {"on": False, "file": str(f)}
    return {"on": f.exists(), "file": str(f)}
