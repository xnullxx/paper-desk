"""Línea de comandos de qqqbots.

  python -m qqqbots run              bots en vivo contra Alpaca PAPER + panel web
  python -m qqqbots supervise        lo mismo, pero lo vuelve a arrancar si se cae o se cuelga (y avisa)
  python -m qqqbots autostart on     arrancar solo (con supervisor) al iniciar sesión en Windows (off / status)
  python -m qqqbots dashboard        solo el panel web
  python -m qqqbots demo             el panel con datos inventados: sin cuenta, sin claves y sin internet
  python -m qqqbots telegram-setup   detecta tu chat de Telegram y lo guarda en .env
  python -m qqqbots check            comprueba las claves de Alpaca y la cuenta paper
  python -m qqqbots backup           copia de seguridad de los datos ahora (qqqbots_data/backups)
  python -m qqqbots restore CARPETA  vuelve a poner una copia (con el programa parado)
  python -m qqqbots app              lo arranca en segundo plano (si no lo está) y abre el panel
  python -m qqqbots stop             lo cierra
  python -m qqqbots plugins          estrategias en Python disponibles y si cargan bien
  python -m qqqbots --version        versión instalada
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
    from . import __version__
    ap = argparse.ArgumentParser(prog="qqqbots", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"Paper Desk {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="Bots en vivo (Alpaca paper) + panel")
    r.add_argument("--no-web", action="store_true", help="Sin panel web")
    r.add_argument("--open", action="store_true", help="Abrir el panel en el navegador al arrancar")
    sv = sub.add_parser("supervise", help="Bots en vivo con reinicio automático si se caen o se cuelgan")
    sv.add_argument("--open", action="store_true", help="Abrir el panel en el navegador al arrancar")
    au = sub.add_parser("autostart", help="Arranque automático al iniciar sesión en Windows")
    au.add_argument("action", choices=["on", "off", "status"])
    d = sub.add_parser("dashboard", help="Solo el panel web")
    d.add_argument("--port", type=int, help="Puerto (por defecto el de .env)")
    dm = sub.add_parser("demo", help="Probarlo con datos inventados (sin cuenta ni claves)")
    dm.add_argument("--port", type=int, help="Puerto (por defecto, el primero libre desde el 8060)")
    dm.add_argument("--no-open", action="store_true", help="No abrir el navegador")
    sub.add_parser("telegram-setup", help="Configura el chat de Telegram")
    sub.add_parser("check", help="Comprueba la conexión con Alpaca")
    sub.add_parser("backup", help="Copia de seguridad de los datos ahora")
    rs = sub.add_parser("restore", help="Vuelve a poner una copia de seguridad (con el programa parado)")
    rs.add_argument("folder", nargs="?", help="Carpeta de qqqbots_data/backups (sin nada: lista las copias)")
    rs.add_argument("--yes", action="store_true", help="No preguntar")
    sub.add_parser("plugins", help="Estrategias en Python disponibles")
    sub.add_parser("app", help="Arranca en segundo plano (si hace falta) y abre el panel")
    sub.add_parser("stop", help="Cierra el programa")
    sub.add_parser("selfcheck", help="Comprueba que todo el programa carga")
    a = ap.parse_args()
    if a.cmd == "demo":  # antes de leer la configuración: carpeta propia y ninguna clave
        from .demo import prepare_env
        prepare_env()
    if a.cmd == "run" and not __import__("os").environ.get("QQQBOTS_SUPERVISED"):  # con supervisor ya lo hace él
        from .updater import pre_start
        pre_start()
    from .logs import setup
    setup(a.cmd)  # cada proceso, su archivo
    logging.getLogger("qqqbots").info("Paper Desk %s · %s", __version__, a.cmd)

    if a.cmd == "run":
        from .engine import run_live
        run_live(with_web=not a.no_web, open_browser=a.open)
    elif a.cmd == "supervise":
        from .supervisor import supervise
        if a.open:
            import threading
            import webbrowser

            from . import config
            threading.Timer(6, webbrowser.open, [f"http://127.0.0.1:{config.DASHBOARD_PORT}"]).start()
        supervise()
    elif a.cmd == "autostart":
        from .supervisor import autostart
        r = autostart(a.action)
        if r.get("error"):
            print(r["error"])
        else:
            print(("Arranque automático ACTIVADO" if r["on"] else "Arranque automático desactivado") + f" ({r['file']})")
    elif a.cmd == "demo":
        from .demo import run
        run(a.port, open_browser=not a.no_open)
    elif a.cmd == "dashboard":
        import uvicorn

        from . import config
        from .web import create_app
        port = a.port or config.DASHBOARD_PORT
        from .remote import announce, bind_host
        announce()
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
    elif a.cmd == "backup":
        from .backup import backup_all
        r = backup_all()
        print(f"Copia hecha en qqqbots_data/backups/{r['folder']}: {len(r['dbs'])} bases y {len(r['files'])} archivos "
              f"({r['bytes'] / 1e6:.1f} MB).")
    elif a.cmd == "restore":
        from .backup import list_backups, restore
        if not a.folder:
            for b in list_backups():
                print(f"  {b['folder']}  ({b['dbs']} bases, {b['bytes'] / 1e6:.1f} MB)")
            print("Uso: qqq.cmd restore CARPETA   (con el programa parado)")
            return
        if not a.yes and input(f"Esto sustituye los datos actuales por la copia {a.folder} (antes guarda una copia de "
                               f"lo actual). ¿Seguro? Escribe SI: ").strip().upper() != "SI":
            print("Cancelado.")
            return
        r = restore(a.folder)
        print(f"Restaurado: {', '.join(r['restored'])}. Lo que había antes está en backups/{r['safety_copy']}.")
    elif a.cmd == "app":
        from .app import launch
        sys.exit(launch())
    elif a.cmd == "stop":
        from .app import stop
        sys.exit(stop())
    elif a.cmd == "selfcheck":
        from .updater import selfcheck
        selfcheck()
        print("Todo carga bien.")
    elif a.cmd == "plugins":
        from .plugins import catalog, dirs
        print("Carpetas: " + " · ".join(str(d) for d in dirs()))
        for p in catalog():
            print(f"  {p['name']}: " + (f"ERROR · {p['error']}" if p.get("error") else f"{p['label']} · parámetros {p['params']}"))


if __name__ == "__main__":
    main()
