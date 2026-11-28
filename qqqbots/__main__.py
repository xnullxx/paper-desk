"""Línea de comandos de qqqbots.

  python -m qqqbots run              bots en vivo contra Alpaca PAPER + panel web
  python -m qqqbots supervise        lo mismo, pero lo vuelve a arrancar si se cae o se cuelga (y avisa)
  python -m qqqbots autostart on     arrancar solo (con supervisor) al iniciar sesión en Windows (off / status)
  python -m qqqbots dashboard        solo el panel web
  python -m qqqbots telegram-setup   detecta tu chat de Telegram y lo guarda en .env
  python -m qqqbots check            comprueba las claves de Alpaca y la cuenta paper
"""
from __future__ import annotations

import argparse
import logging
import sys


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")

    ap = argparse.ArgumentParser(prog="qqqbots", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="Bots en vivo (Alpaca paper) + panel")
    r.add_argument("--no-web", action="store_true", help="Sin panel web")
    sub.add_parser("supervise", help="Bots en vivo con reinicio automático si se caen o se cuelgan")
    au = sub.add_parser("autostart", help="Arranque automático al iniciar sesión en Windows")
    au.add_argument("action", choices=["on", "off", "status"])
    d = sub.add_parser("dashboard", help="Solo el panel web")
    d.add_argument("--port", type=int, help="Puerto (por defecto el de .env)")
    sub.add_parser("telegram-setup", help="Configura el chat de Telegram")
    sub.add_parser("check", help="Comprueba la conexión con Alpaca")
    a = ap.parse_args()

    if a.cmd == "run":
        from .engine import run_live
        run_live(with_web=not a.no_web)
    elif a.cmd == "supervise":
        from .supervisor import supervise
        supervise()
    elif a.cmd == "autostart":
        from .supervisor import autostart
        r = autostart(a.action)
        if r.get("error"):
            print(r["error"])
        else:
            print(("Arranque automático ACTIVADO" if r["on"] else "Arranque automático desactivado") + f" ({r['file']})")
    elif a.cmd == "dashboard":
        import uvicorn

        from . import config
        from .web import create_app
        port = a.port or config.DASHBOARD_PORT
        from .remote import bind_host
        print(f"Panel: http://127.0.0.1:{port}  (Ctrl+C para salir)")
        uvicorn.run(create_app(), host=bind_host(), port=port, log_level="warning")
    elif a.cmd == "telegram-setup":
        from .telegram import setup_chat
        setup_chat()
    elif a.cmd == "check":
        from .broker_alpaca import AlpacaBroker
        b = AlpacaBroker()
        acct = b.check()
        print(f"Cuenta {'PAPER' if acct['paper'] else 'REAL'} · equity ${acct['equity']:,.2f} · "
              f"poder de compra ${acct['buying_power']:,.2f}")
        c = b.clock()
        print(f"Mercado abierto: {c.is_open} · próxima apertura {c.next_open} · próximo cierre {c.next_close}")


if __name__ == "__main__":
    main()
