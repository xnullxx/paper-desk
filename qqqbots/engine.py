"""Bucle principal en vivo (Alpaca paper): los bots NOISE y los bots creados desde el panel.

Cada minuto descarga las velas de hoy de cada índice que siga algún bot (QQQ, SPY...), se las pasa a sus bots
para que decidan, y cada ~2 s revisa los precios de las posiciones abiertas (stops, objetivo, cierre del día).
Si un bot falla, avisa una vez y los demás siguen. La salud del programa (para el panel) va en la base "system".
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time as _time
from datetime import date, datetime, time, timedelta

from . import config, limits, livecheck
from .store import Store
from .supervisor import keep_awake
from .telegram import Telegram

log = logging.getLogger("qqqbots")


def start_web(open_browser: bool = False) -> None:
    import uvicorn

    from .web import create_app

    app = create_app()

    def serve():
        uvicorn.run(app, host=host, port=config.DASHBOARD_PORT, log_level="warning")

    from .remote import announce, bind_host, lan_ips
    announce()
    host = bind_host()
    threading.Thread(target=serve, daemon=True).start()
    if open_browser:
        import webbrowser
        threading.Timer(2.5, webbrowser.open, [f"http://127.0.0.1:{config.DASHBOARD_PORT}"]).start()
    log.info("Panel web: http://127.0.0.1:%s", config.DASHBOARD_PORT)
    if host == "0.0.0.0":
        log.info("Acceso desde el móvil activado: http://%s:%s (pide el código de acceso)",
                 (lan_ips() or ["<IP de este PC>"])[0], config.DASHBOARD_PORT)


class _Side:
    """Envuelve un bot: si falla, avisa una vez (y otra si se recupera tras un día nuevo) y nunca para el bucle."""

    def __init__(self, trader, label: str):
        self.trader = trader
        self.label = label
        self.alerted = False

    def __call__(self, fn) -> None:
        try:
            fn(self.trader)
        except Exception as e:  # noqa: BLE001
            log.exception("%s: error", self.label)
            if not self.alerted:
                self.alerted = True
                try:
                    self.trader.alert(f"{self.label}: error (los demás bots siguen): {type(e).__name__}: {str(e)[:150]}")
                except Exception:  # noqa: BLE001  ni el aviso se puede guardar (disco): los demás bots siguen igual
                    log.exception("%s: no pude avisar del error", self.label)


RISK_DEFAULTS = {"max_daily_loss": 0.0, "max_weekly_loss": 0.0, "max_monthly_loss": 0.0, "max_exposure": 0.0, "server_stops": False,
                 "same_bet": "avisar", "drift_pct": 0.0}
ACCOUNT_LIMITS = {"day": "max_daily_loss", "week": "max_weekly_loss", "month": "max_monthly_loss"}
BOT_LIMITS = {"day": "max_loss_day", "week": "max_loss_week", "month": "max_loss_month"}


def risk_settings(system: Store) -> dict:
    """Límites de toda la cuenta (Ajustes → Riesgo). 0 = sin límite."""
    try:
        d = json.loads(system.get_meta("risk") or "{}")
    except ValueError:
        d = {}
    return {**RISK_DEFAULTS, **{k: v for k, v in d.items() if k in RISK_DEFAULTS}}


def save_risk(system: Store, patch: dict) -> dict:
    """Guarda los límites. Un valor vacío, negativo o que no es un número se rechaza (ValueError): nunca apaga un límite
    sin querer. Para quitarlo hay que poner 0."""
    cur = risk_settings(system)
    for k in (*ACCOUNT_LIMITS.values(), "max_exposure"):
        if k in patch:
            cur[k] = limits.clean_limit(patch[k])
    if "drift_pct" in patch:
        cur["drift_pct"] = min(limits.clean_limit(patch["drift_pct"]), 100.0)
    if "same_bet" in patch:
        if patch["same_bet"] not in limits.SAME_BET:
            raise ValueError("Opción no válida.")
        cur["same_bet"] = patch["same_bet"]
    if "server_stops" in patch:
        cur["server_stops"] = bool(patch["server_stops"])
    system.set_meta("risk", json.dumps(cur))
    return cur


class Risk:
    """Límites: pérdida máxima por día, semana y mes sumando todos los bots (al llegar, vende todo y pausa), la de cada
    bot (vende y pausa solo ese), dinero invertido a la vez como máximo y apuestas repetidas."""

    def __init__(self, system: Store):
        self.system = system
        self.bots = None
        self.now = lambda: datetime.now(config.ET)
        self.alert = None             # lo pone el programa: avisar por Telegram y el panel
        self._told: set = set()
        self._gone: dict = {}

    @property
    def settings(self) -> dict:
        return risk_settings(self.system)

    def traders(self) -> list:
        return self.bots.traders() if self.bots else []

    def tripped(self, day: date, kind: str = "day") -> bool:
        if kind == "day" and self.system.get_meta("risk_tripped") == day.isoformat():
            return True
        return limits.is_tripped(self.system, kind, day, self.settings[ACCOUNT_LIMITS[kind]])

    def bot_tripped(self, trader, day: date) -> str | None:
        if trader is None:
            return None
        ds = trader.store.get_desk()
        return next((k for k in limits.PERIODS if limits.is_tripped(trader.store, k, day, getattr(ds, BOT_LIMITS[k]))), None)

    def invested(self, exclude=None) -> float:
        return sum(t.position["qty"] * (t.position.get("bid") or t.position["buy"])
                   for t in self.traders() if t is not exclude and t.position and not t.position.get("virtual"))

    def gate(self, trader, cost: float) -> str | None:
        st = self.settings
        today = self.now().date()
        for kind, key in ACCOUNT_LIMITS.items():
            if st[key] and self.tripped(today, kind):
                return f"account {'daily' if kind == 'day' else kind + 'ly'} loss limit reached"
        kind = self.bot_tripped(trader, today)
        if kind:
            return f"límite de pérdida {limits.NAMES[kind]} de este bot alcanzado"
        if st["max_exposure"]:
            inv = self.invested(trader)
            if inv + cost > st["max_exposure"]:
                return f"account limit: ${inv:,.0f} already invested (max ${st['max_exposure']:,.0f})"
        side = getattr(trader, "opening_side", None)
        if side and st["same_bet"] != "nada" and not getattr(trader, "virtual", False):
            why = limits.same_bet(trader, side, self.traders(), today)
            if why and st["same_bet"] == "bloquear":
                return why
            if why and self.alert and (trader.name, today) not in self._told:  # una vez al día por bot
                self._told.add((trader.name, today))
                self.alert(f"{trader.name}: abre una apuesta repetida. {why}: si va mal, pierden los dos a la vez.")
        return None

    def today_pnl(self, day: date) -> float:
        return self.pnl(day, "day")

    def pnl(self, day: date, kind: str) -> float:
        since, key = limits.period_start(day, kind), (kind, day)
        hit = self._gone.get(key)
        if not hit or _time.monotonic() - hit[0] > 60:  # los que ya no están en marcha cambian poco: una vez por minuto
            try:
                v = limits.retired_pnl({t.store.mode for t in self.traders()}, since)
            except Exception:  # noqa: BLE001
                log.exception("No pude sumar los bots retirados")
                v = hit[1] if hit else 0.0
            hit = self._gone[key] = (_time.monotonic(), v)
        return round(sum(limits.bot_pnl(t, since) for t in self.traders()) + hit[1], 2)

    def check(self, now: datetime, alert) -> bool:
        """Si la pérdida (cerrado + abierto) llega a un límite: vende, pausa y avisa. La cuenta entera o solo ese bot."""
        st, day, hit = self.settings, now.date(), False
        for kind, key in ACCOUNT_LIMITS.items():
            lim = st[key]
            if not lim or self.tripped(day, kind):
                continue
            pnl = self.pnl(day, kind)
            if pnl > -lim:
                continue
            hit = True
            limits.set_trip(self.system, kind, day, lim)
            if kind == "day":
                self.system.set_meta("risk_tripped", day.isoformat())
            for t in self.traders():
                self._stop(t, "account limit")
            alert(f"Límite de pérdida {limits.NAMES[kind]} de la cuenta alcanzado ({pnl:+.2f} $; máximo −{lim:,.2f} $): "
                  f"vendo todo lo abierto y pauso todos los bots. {limits.UNTIL[kind]}; después, reactívalos en Ajustes o con /reanudar.")
        for t in self.traders():
            if getattr(t, "virtual", False):
                continue
            ds = t.store.get_desk()
            for kind, key in BOT_LIMITS.items():
                lim = getattr(ds, key)
                if not lim or limits.is_tripped(t.store, kind, day, lim):
                    continue
                pnl = limits.bot_pnl(t, limits.period_start(day, kind))
                if pnl > -lim:
                    continue
                hit = True
                limits.set_trip(t.store, kind, day, lim)
                self._stop(t, "bot limit")
                alert(f"{t.name}: límite de pérdida {limits.NAMES[kind]} alcanzado ({pnl:+.2f} $; máximo −{lim:,.2f} $): "
                      f"vendo lo que tenga y lo pauso. Los demás bots siguen. {limits.UNTIL[kind].replace('abren', 'abre')}.")
        return hit

    @staticmethod
    def _stop(t, src: str) -> None:
        t.store.update_desk({"paused": True})
        if t.position and not any(c["cmd"] == "flatten" for c in t.store.pending_commands()):
            t.store.push_command("flatten", src=src)

    def check_drift(self, day: date, alert) -> list[str]:
        """Tras el cierre: pausa los bots cuyo resultado real acumulado está muy por debajo de su simulación."""
        lim, out = self.settings["drift_pct"], []
        if not lim:
            return out
        for t in self.traders():
            if getattr(t, "virtual", False) or t.store.get_desk().paused:
                continue
            d = limits.drift(t.store, day, t.capital or t.equity())
            if d and d["pct"] * 100 <= -lim:
                t.store.update_desk({"paused": True})
                out.append(t.name)
                alert(f"{t.name}: lo pauso porque se aleja de su simulación. En los últimos {d['days']} días con operaciones lleva "
                      f"{d['live']:+.2f} $ y la simulación {d['sim']:+.2f} $ ({d['pct'] * 100:+.1f} % del capital; máximo −{lim:g} %). "
                      "Mira el resumen de cada día en Historial antes de reactivarlo.")
        return out


class Bots:
    """Los bots en marcha: los NOISE fijos y los creados en el panel (se arrancan o retiran sin reiniciar)."""

    def __init__(self, broker, make_tg=None, risk: Risk | None = None):
        from .noise_live import SPECS, NoiseTrader, describe

        self.risk = risk
        if risk:
            risk.bots = self
        self.broker = broker
        self.make_tg = make_tg or (lambda store, prefix: Telegram(store=store, prefix=prefix))
        self.sides: list[_Side] = []
        self._seen_off: set[str] = set()
        self.custom: dict[str, _Side] = {}
        for mode, spec in SPECS.items():
            st = Store(mode)
            t = NoiseTrader(st, broker, self.make_tg(st, spec["tag"]), spec=spec)
            self.decorate(t)
            self.sides.append(_Side(t, spec["name"]))
            ds = st.get_desk()
            log.info("%s: capital inicial $%.2f · ahora $%.2f%s%s · %s", spec["name"], ds.capital, t.equity(),
                     " (reinvierte)" if ds.compound else "", " · EN PAUSA" if ds.paused else "", describe(spec, t.cfg))

    def decorate(self, t) -> None:
        if self.risk:
            t.risk_gate = self.risk.gate
            t.server_stops = lambda: self.risk.settings["server_stops"]

    def set_broker(self, broker) -> None:
        self.broker = broker
        for s in self.sides:
            s.trader.broker = broker

    def each(self, fn) -> None:
        for s in list(self.sides):
            s(fn)

    def traders(self) -> list:
        return [s.trader for s in self.sides]

    def reconcile(self, alert) -> None:
        """Compara lo que hay en Alpaca con la suma de todos los bots (dos bots pueden tener el mismo ETF). Avisa cuando
        la diferencia cambia, no cada cinco minutos."""
        real = [t for t in self.traders() if not t.virtual and not (t.position and t.position.get("virtual"))]
        mine: dict[str, float] = {}
        for t in real:
            if t.position:
                mine[t.position["etf"]] = mine.get(t.position["etf"], 0.0) + t.position["qty"]
        held = self.broker.positions({s for t in real for pair in t.spec["pairs"].values() for s in pair if s})
        bad = {sym: (held.get(sym, 0), mine.get(sym, 0)) for sym in sorted(set(held) | set(mine))
               if abs(held.get(sym, 0) - mine.get(sym, 0)) > 1e-4}
        if bad != getattr(self, "_bad", {}):
            for sym, (a, b) in bad.items():
                if getattr(self, "_bad", {}).get(sym) != (a, b):
                    alert(f"No cuadra la posición de {sym}: en Alpaca hay {a:g} y los bots suman {b:g}. Revísalo en Alpaca.")
            if not bad:
                alert("Las posiciones vuelven a cuadrar con Alpaca.")
        self._bad = bad

    def sync_custom(self, now: datetime, day: date | None) -> None:
        from . import custom_bots as CB
        for bot in CB.load_all(include_archived=True):
            bid, want = bot["id"], bool(bot.get("active") and not bot.get("archived"))
            if not want and bid not in self.custom and bid not in self._seen_off:
                self._seen_off.add(bid)  # apagado pero con una operación abierta (p. ej. de un día para otro): hay que seguirla
                if (config.DATA_DIR / f"{bid}.db").exists() and Store(bid).open_trades():
                    want = True
            if want and bid not in self.custom:
                st = Store(bid)
                spec = CB.spec_for(bot)
                t = CB.CustomTrader(st, self.broker, self.make_tg(st, spec["tag"]), bid)
                self.decorate(t)
                s = _Side(t, bot["name"])
                self.custom[bid] = s
                self.sides.append(s)
                log.info("Bot creado %s (%s) en marcha · capital $%.2f", bot["name"], bid, t.equity())
                if day:
                    s(lambda n: n.start_day(day, now))
            elif not want and bid in self.custom and not (self.custom[bid].trader.position or self.custom[bid].trader.working
                                                                  or self.custom[bid].trader.store.open_trades()):
                self.sides.remove(self.custom.pop(bid))
                log.info("Bot creado %s (%s) retirado", bot["name"], bid)


class Watchdog:
    """Avisa por Telegram (una vez, y otra al recuperarse) de los problemas que no se ven desde el móvil."""

    def __init__(self, tg: Telegram, system: Store):
        self.tg, self.system = tg, system
        self.errors = 0
        self.last_error: str | None = None
        self.error_alerted = False
        self.lag_alerted = False
        self.alpaca = "ok"
        self.account: dict | None = None
        self.last_account = 0.0

    def alert(self, text: str) -> None:
        try:
            self.system.event("system", "alert", text)
        except Exception:  # noqa: BLE001  si falla el disco, al menos que llegue por Telegram (y que no tumbe el programa)
            log.exception("No pude guardar el aviso")
        log.warning(text)
        self.tg.send(f"⚠️ {text}")

    def refresh_account(self, broker) -> None:
        """Saldo de la cuenta para el panel (cada minuto; un fallo aquí no es grave)."""
        if _time.monotonic() - self.last_account < 60:
            return
        self.last_account = _time.monotonic()
        try:
            a = broker.check()
            self.account = {"equity": a["equity"], "last_equity": a.get("last_equity"),
                            "buying_power": a["buying_power"], "at": datetime.now(config.ET).isoformat()}
        except Exception as e:  # noqa: BLE001
            log.warning("No pude leer la cuenta de Alpaca: %s", e)

    def new_day(self) -> None:
        self.lag_alerted = False

    def loop_ok(self) -> None:
        if self.error_alerted:
            self.alert("Recuperado: el programa vuelve a funcionar con normalidad.")
        self.errors, self.error_alerted, self.alpaca = 0, False, "ok"

    def loop_error(self, e: Exception) -> None:
        self.errors += 1
        self.last_error = f"{type(e).__name__}: {e}"[:200]
        self.alpaca = "error"
        if self.errors >= config.WATCHDOG_ERRORS and not self.error_alerted:
            self.error_alerted = True
            self.alert(f"{self.errors} errores seguidos en el programa (¿Alpaca?). Último: {self.last_error}")

    def check_bars(self, now: datetime, last_bar_t: datetime | None) -> None:
        if now.time() < time(9, 30 + config.WATCHDOG_BAR_LAG_MIN + 1):
            return
        ref = last_bar_t + timedelta(minutes=1) if last_bar_t else now.replace(hour=9, minute=30, second=0)
        lag = (now - ref).total_seconds() / 60
        if lag > config.WATCHDOG_BAR_LAG_MIN and not self.lag_alerted:
            self.lag_alerted = True
            self.alert(f"No llegan velas nuevas desde hace {lag:.0f} min (última: {last_bar_t:%H:%M} Nueva York)."
                       if last_bar_t else f"Todavía no hay velas de hoy ({lag:.0f} min después de la apertura).")
        elif lag <= 1.5 and self.lag_alerted:
            self.lag_alerted = False
            self.alert("Las velas vuelven a llegar.")


STATE_TEXT = {"paper": "En marcha · cuenta paper", "closed": "Mercado cerrado", "error": "Error · reintentando",
              "setup": "Falta conectar Alpaca (Ajustes → Conexiones)"}


def write_health(system: Store, tg: Telegram, clock, now: datetime, state: str, last_bar_t, wd: Watchdog) -> None:
    h = {
        "state": state, "state_text": STATE_TEXT.get(state, state), "updated": now.isoformat(),
        "last_bar": last_bar_t.isoformat() if last_bar_t else None,
        "alpaca": wd.alpaca, "errors": wd.errors, "last_error": wd.last_error,
        "telegram": ("off" if not tg.enabled else "error" if tg.last_error else "ok"),
        "telegram_error": tg.last_error,
        "next_open": clock.next_open.astimezone(config.ET).isoformat() if clock else None,
        "next_close": clock.next_close.astimezone(config.ET).isoformat() if clock else None,
        "is_open": bool(clock.is_open) if clock else None,
        "account": wd.account,
        "supervised": os.environ.get("QQQBOTS_SUPERVISED") == "1",
    }
    system.set_meta("health", json.dumps(h))


def alpaca_keys() -> tuple:
    """Todo lo que, al cambiar, obliga a conectar otra vez."""
    return (config.ALPACA_API_KEY, config.ALPACA_SECRET_KEY, config.ALPACA_PAPER, config.BROKER, config.TRADIER_TOKEN, config.TRADIER_ACCOUNT)


def connect(system: Store, tg: Telegram, wd: Watchdog, sleep=_time.sleep):
    """Conecta con la cuenta paper de Alpaca. Si faltan las claves o no valen, espera (el panel sigue abierto para
    ponerlas en Ajustes → Conexiones) y lo vuelve a intentar en cuanto cambian, o cada minuto."""
    from . import brokers

    told = None
    while True:
        keys, tried = alpaca_keys(), _time.monotonic()
        if not config.has_alpaca():
            err = "Faltan las claves de Alpaca"
        elif not config.ALPACA_PAPER:
            err = "ALPACA_PAPER=false: este programa solo opera en la cuenta paper"
        else:
            try:
                broker = brokers.make()
                acct = broker.check()
                log.info("%s · equity $%.2f · buying power $%.2f", brokers.NAMES[brokers.current()], acct["equity"], acct["buying_power"])
                wd.alpaca, wd.last_error = "ok", None
                return broker
            except Exception as e:  # noqa: BLE001
                err = f"No pude conectar con {brokers.NAMES[brokers.current()]}: {type(e).__name__}"
        if err != told:
            log.warning("%s · ponlas en el panel: Ajustes → Conexiones (http://%s:%s)", err, config.DASHBOARD_HOST,
                        config.DASHBOARD_PORT)
            told = err
        wd.alpaca, wd.last_error = "setup", err
        write_health(system, tg, None, datetime.now(config.ET), "setup", None, wd)
        while alpaca_keys() == keys and _time.monotonic() - tried < 60:
            sleep(2)


def run_live(with_web: bool = True, open_browser: bool = False) -> None:
    from .telegram import CommandListener

    from .backup import restore_pending
    restored = restore_pending()  # antes de abrir ninguna base
    system = Store("system")
    if restored:
        log.warning(restored["text"])
        system.event("system", "cmd" if restored["ok"] else "alert", restored["text"])
    tg = Telegram(store=system)
    wd = Watchdog(tg, system)
    if with_web:
        start_web(open_browser)
    if not tg.enabled:
        log.warning("Telegram sin conectar: se conecta en el panel (Ajustes → Conexiones)")
    broker = connect(system, tg, wd)
    keys = alpaca_keys()
    risk = Risk(system)
    risk.alert = wd.alert
    bots = Bots(broker, risk=risk)
    try:
        n = broker.cancel_open_orders()
        if n:
            wd.alert(f"Al arrancar: cancelé {n} orden(es) que habían quedado abiertas.")
    except Exception as e:  # noqa: BLE001
        log.warning("No pude cancelar órdenes pendientes: %s", e)
    CommandListener(tg, lambda: [(t.name, t.store) for t in bots.traders()]).start()  # espera si Telegram no está

    from .events import keep_fresh  # calendario de resultados / IPC / empleo: cada semana, sin frenar el arranque
    threading.Thread(target=keep_fresh, daemon=True, name="events").start()
    tg.send("🤖 <b>Paper Desk</b> en marcha (cuenta paper). Escribe /ayuda para ver los comandos.")

    current_day: date | None = None
    last_bar_t: datetime | None = None
    warm: dict[str, list] = {}       # velas de días anteriores por índice (para los indicadores de los bots creados)
    last_rec = last_sync = 0.0
    clock = None
    from .session import Sessions, daily_mismatch
    sessions = Sessions()
    from . import updater
    born = _time.monotonic()

    while True:
        try:
            if alpaca_keys() != keys:  # claves nuevas desde el panel (solo se permite sin operaciones abiertas)
                log.info("Claves de Alpaca nuevas: vuelvo a conectar")
                broker = connect(system, tg, wd)
                keys = alpaca_keys()
                bots.set_broker(broker)
                current_day, last_bar_t = None, None  # empieza el día otra vez con la cuenta nueva
                wd.alert("Conectado a la cuenta nueva.")
            clock = sessions.clock(broker.clock())  # solo la sesión regular, aunque la bolsa abra de noche (session.py)
            now = datetime.now(config.ET)
            if _time.monotonic() - last_sync >= 30:
                last_sync = _time.monotonic()
                try:
                    bots.sync_custom(now, current_day if clock.is_open and current_day == now.date() else None)
                except Exception:  # noqa: BLE001  un registro roto no debe parar a los demás bots
                    log.exception("No pude leer los bots creados")

            if not clock.is_open:
                keep_awake(False)
                # informe "real frente a simulado", una vez, ~25 min después del cierre (datos completos del día)
                if current_day and now.date() == current_day and system.get_meta("livecheck_day") != current_day.isoformat():
                    sess = max((t.session_min for t in bots.traders()), default=390)
                    if now >= datetime.combine(current_day, time(9, 30), config.ET) + timedelta(minutes=sess + 25):
                        system.set_meta("livecheck_day", current_day.isoformat())
                        lines = []
                        for t in bots.traders():
                            r = livecheck.run(t, current_day)
                            if r.get("error"):
                                lines.append(f"<b>{t.name}</b>: sin informe ({r['error'][:80]})")
                            else:
                                lines.append(livecheck.telegram_text(r))
                        if lines:
                            tg.send("🔬 <b>Resumen de hoy: lo que hizo y lo que se esperaba</b>\n" + "\n".join(lines))
                        risk.check_drift(current_day, wd.alert)
                        for und in sorted({t.und for t in bots.traders() if not config.is_crypto(t.und)}):
                            try:  # ¿las velas diarias siguen siendo las de la sesión regular?
                                warn = daily_mismatch(und, current_day, sess)
                                if warn:
                                    wd.alert(warn)
                            except Exception as e:  # noqa: BLE001
                                log.warning("No pude comprobar la vela diaria de %s: %s", und, e)
                # tras el cierre (también los días de cierre anticipado a las 13:00): resumen del día, una vez
                if current_day and system.get_meta("summary_day") != current_day.isoformat() \
                        and now.date() == current_day and now.time() >= time(12, 0):
                    bots.each(lambda t: t.flatten("End of day", now))
                    bots.each(lambda t: t.summary(now))
                    system.set_meta("summary_day", current_day.isoformat())
                    try:  # copia de seguridad de los datos, una vez al día
                        from .backup import backup_all
                        b = backup_all()
                        log.info("Copia de seguridad: backups/%s (%d bases)", b["folder"], len(b["dbs"]))
                    except Exception as e:  # noqa: BLE001
                        wd.alert(f"No pude hacer la copia de seguridad diaria: {str(e)[:120]}")
                    try:  # informes semanal / mensual en la última sesión de la semana o del mes
                        from . import reports
                        reports.maybe_send(system, tg, [(t.name, t.store) for t in bots.traders()], current_day)
                    except Exception:  # noqa: BLE001
                        log.exception("No pude preparar el informe semanal/mensual")
                bots.each(lambda t: t.process_commands(now, can_trade=False))
                bots.each(lambda t: t.publish_status(now))
                wd.refresh_account(broker)
                write_health(system, tg, clock, now, "closed", last_bar_t, wd)
                wd.loop_ok()
                if born and _time.monotonic() - born > updater.OK_AFTER_S:
                    born = 0.0
                    updater.confirm()
                wait = (clock.next_open.astimezone(config.ET) - now).total_seconds()
                _time.sleep(max(5, min(10, wait)))
                continue

            keep_awake(True)
            today = now.date()
            if current_day != today:
                current_day, last_bar_t = today, None
                warm.clear()
                for s in bots.sides:
                    s.alerted = False
                bots.each(lambda t: t.start_day(today, now))
                wd.new_day()
                log.info("Nuevo día %s · %d bots", today, len(bots.sides))

            close_t = clock.next_close.astimezone(config.ET)
            expected = now.replace(second=0, microsecond=0) - timedelta(minutes=1)
            if now.second >= 2 and (last_bar_t is None or expected > last_bar_t):
                open_dt = datetime.combine(today, time(9, 30), config.ET)
                by_und: dict[str, list] = {}
                for und in sorted({t.und for t in bots.traders()}):
                    try:
                        by_und[und] = [b for b in broker.bars(open_dt, symbol=und) if b.t <= expected]
                    except Exception as e:  # noqa: BLE001
                        log.warning("Velas de %s no disponibles: %s", und, e)
                ref = by_und.get("QQQ") or next((v for v in by_und.values() if v), [])
                if ref and (ref[-1].t >= expected or now.second >= 15) and (last_bar_t is None or ref[-1].t > last_bar_t):
                    for und, ub in by_und.items():
                        if und not in warm:
                            try:
                                warm[und] = broker.bars(open_dt - timedelta(days=5), open_dt - timedelta(minutes=1),
                                                        symbol=und)[-400:]
                            except Exception:  # noqa: BLE001
                                warm[und] = []
                    entries_open = now < close_t - timedelta(minutes=20)

                    def feed(t):
                        ub = by_und.get(t.und) or []
                        if ub:
                            t.store.save_bars(ub)  # el día entero (≤390 filas): el panel dibuja la sesión aunque se reinicie
                            t.on_bars(warm.get(t.und, []), ub, now, entries_open=entries_open)
                        t.publish_status(now)

                    bots.each(feed)
                    last_bar_t = ref[-1].t

            bots.each(lambda t: t.on_tick(now, close_t))
            risk.check(now, wd.alert)
            bots.each(lambda t: t.process_commands(now, can_trade=True))
            if _time.monotonic() - last_rec >= config.RECONCILE_EVERY_S:
                last_rec = _time.monotonic()
                bots.reconcile(wd.alert)
            wd.check_bars(now, last_bar_t)
            wd.refresh_account(broker)
            write_health(system, tg, clock, now, "paper", last_bar_t, wd)
            wd.loop_ok()
            if born and _time.monotonic() - born > updater.OK_AFTER_S:
                born = 0.0
                updater.confirm()
            _time.sleep(2)
        except KeyboardInterrupt:
            raise
        except Exception as e:  # noqa: BLE001
            log.exception("Error en el bucle; reintento en 10 s")
            wd.loop_error(e)
            try:
                write_health(system, tg, clock, datetime.now(config.ET), "error", last_bar_t, wd)
            except Exception:  # noqa: BLE001
                pass
            _time.sleep(10)
