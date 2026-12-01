"""Modo demo: el panel entero con un mercado inventado. Sin cuenta, sin claves, sin internet y en su propia carpeta.

    python -m qqqbots demo            abre el panel de la demo (puerto 8060 o el primero libre)

El mercado es siempre el mismo para la misma fecha (números al azar con semilla fija): los índices se parecen entre sí, los
ETFs 3x se mueven el triple que el suyo y los inversos al revés. Las simulaciones, el creador y las operaciones usan el
código de verdad del programa; lo único inventado son los precios. No se conecta a nada ni envía órdenes a ningún sitio.
"""
from __future__ import annotations

import os
import sys
import threading
import time as _time
from datetime import date, datetime, time, timedelta
from pathlib import Path

START = date(2023, 1, 3)
ANCHOR = date(2026, 6, 1)      # los ETFs valen lo que dice BASE ese día
PORTS = range(8060, 8070)
IDLE_MIN = 30                  # abierta desde el panel: se cierra sola tras este rato sin usarla
SECRETS = ("ALPACA_API_KEY", "ALPACA_SECRET_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "DISCORD_WEBHOOK_URL", "SMTP_HOST", "SMTP_PORT",
           "SMTP_USER", "SMTP_PASSWORD", "ALERT_EMAIL_TO", "FRED_API_KEY", "PANEL_TOKEN", "REMOTE_ACCESS", "NTFY_TOPIC", "QQQBOTS_SUPERVISED",
           "BROKER", "TRADIER_TOKEN", "TRADIER_ACCOUNT")
HOLIDAYS = {(1, 1), (6, 19), (7, 4), (12, 25)}
PRICES = {"QQQ": 520.0, "SPY": 600.0, "IWM": 220.0, "DIA": 430.0, "SOXX": 240.0}
BETAS = {"QQQ": 1.15, "SPY": 1.0, "IWM": 1.1, "DIA": 0.85, "SOXX": 1.6, "XLK": 1.2, "TLT": -0.15, "GLD": 0.1}
last_request = _time.time()


def data_dir() -> Path:
    return Path(os.environ.get("QQQBOTS_DEMO_DIR") or Path(__file__).resolve().parent.parent / "qqqbots_data" / "demo")


def prepare_env() -> None:
    """Antes de importar nada que lea la configuración: carpeta propia y ninguna clave de la persona."""
    d = data_dir()
    (d / "privado").mkdir(parents=True, exist_ok=True)
    (d / ".env").write_text("", encoding="utf-8")
    for k in SECRETS:
        os.environ[k] = ""
    os.environ.update(QQQBOTS_DEMO="1", QQQBOTS_DATA_DIR=str(d), QQQBOTS_ENV_FILE=str(d / ".env"), QQQBOTS_PRIVATE_DIR=str(d / "privado"))


# ============================================================================= mercado inventado

def trading_days(until: date) -> list[date]:
    n = (until - START).days + 1
    return [d for d in (START + timedelta(days=i) for i in range(n)) if d.weekday() < 5 and (d.month, d.day) not in HOLIDAYS]


def etf_map() -> dict[str, tuple[str, float]]:
    """Cada símbolo que se puede comprar -> (mercado que sigue, cuánto se mueve respecto a él)."""
    from .custom_rules import UNDERLYINGS
    out: dict[str, tuple[str, float]] = {}
    for und, u in UNDERLYINGS.items():
        out[und] = (und, 1.0)
        for lev, (bull, bear) in u["pairs"].items():
            if bull and bull != und:
                out.setdefault(bull, (und, float(lev)))
            if bear:
                out.setdefault(bear, (und, -float(lev)))
    return out


class Market:
    """Rendimientos por minuto de cada mercado, iguales en cada arranque."""

    def __init__(self, until: date):
        import numpy as np
        self.np = np
        self.days = trading_days(until)
        self.index = {d: i for i, d in enumerate(self.days)}
        n = len(self.days)
        x = np.arange(390)
        self.shape = 0.75 + 0.9 * np.exp(-x / 35) + 0.5 * np.exp(-(389 - x) / 30)  # más movimiento al abrir y al cerrar
        self.shape /= np.sqrt((self.shape ** 2).sum())
        r = np.random.default_rng(20230103)
        big = max(n, 2000)  # siempre el mismo número de sorteos: añadir días no cambia los anteriores
        self.vol = (0.0085 * np.exp(0.45 * r.standard_normal(big)))[:n]
        self.gap = (r.standard_normal(big) * 0.0045)[:n]
        self.trend = (r.standard_normal(big) * (r.random(big) < 0.35) * 0.011 + 0.00035)[:n]
        self.mkt = np.stack([np.random.default_rng(7_000_000 + d.toordinal()).standard_normal(390) for d in self.days]) if n else np.zeros((0, 390))
        self.map = etf_map()
        self._ret: dict = {}
        self._day: dict = {}

    def returns(self, und: str):
        """(hueco de apertura por día, rendimiento de cada minuto) del mercado."""
        if und not in self._ret:
            np = self.np
            seed = sum(ord(c) * 131 ** i for i, c in enumerate(und)) % 2_000_000_000
            beta = BETAS.get(und, 1.3)
            r = np.random.default_rng(seed)
            own_gap = (r.standard_normal(2000) * 0.003)[:len(self.days)] if len(self.days) <= 2000 else r.standard_normal(len(self.days)) * 0.003
            own = np.stack([np.random.default_rng(seed + d.toordinal()).standard_normal(390) for d in self.days])
            m = beta * self.mkt * self.vol[:, None] * self.shape + own * (0.0035 + 0.002 * abs(beta)) * self.shape
            m = m + (beta * self.trend / 390)[:, None]
            self._ret[und] = (beta * self.gap + own_gap, m)
        return self._ret[und]

    def closes(self, sym: str):
        """(aperturas, matriz de cierres por minuto) de un símbolo."""
        np = self.np
        und, lev = self.map.get(sym, (sym, 1.0))
        gap, m = self.returns(und)
        g, mm = np.clip(1 + lev * gap, 0.5, 2), np.clip(1 + lev * m, 0.9, 1.1)
        intra = np.cumprod(mm, axis=1)
        day = g * intra[:, -1]
        start = np.concatenate([[1.0], np.cumprod(day)[:-1]]) * g  # precio de apertura relativo
        i = max(0, min(len(self.days) - 1, self.index.get(ANCHOR, len(self.days) - 1)))
        base = PRICES.get(sym, 60.0 if lev != 1.0 else 150.0) / (start[i] * intra[i, -1])
        opens = start * base
        return opens, opens[:, None] * intra

    def day(self, sym: str, d: date):
        from .noise import Day
        key = (sym, d)
        if key not in self._day:
            if sym not in self._day:
                self._day[sym] = self.closes(sym)
            opens, c = self._day[sym]
            i = self.index.get(d)
            if i is None:
                return None
            np = self.np
            r = np.random.default_rng(d.toordinal() + len(sym) * 97)
            cl = c[i]
            op = np.concatenate([[opens[i]], cl[:-1]])
            w = np.abs(r.standard_normal(390)) * 0.00018 * cl
            dd = Day(d, 390)
            dd.o, dd.c = [round(float(x), 4) for x in op], [round(float(x), 4) for x in cl]
            dd.h = [round(float(x), 4) for x in np.maximum(op, cl) + w]
            dd.l = [round(float(x), 4) for x in np.minimum(op, cl) - w]
            dd.v = [float(int(x)) for x in (self.shape * 390 * 900 * (0.6 + r.random(390)))]
            if len(self._day) > 6000:
                self._day = {k: v for k, v in self._day.items() if isinstance(k, str)}
            self._day[key] = dd
        return self._day[key]

    def daily(self, sym: str) -> dict:
        opens, c = self.closes(sym)
        hi, lo = self.np.maximum(opens, c.max(axis=1)), self.np.minimum(opens, c.min(axis=1))
        return {d: (round(float(opens[i]), 4), round(float(hi[i]), 4), round(float(lo[i]), 4), round(float(c[i, -1]), 4), 5e6)
                for i, d in enumerate(self.days)}


def install(mk: Market) -> None:
    """Cambia las fuentes de datos del programa por el mercado inventado."""
    from . import connections, events, market, noise
    from . import config
    from .indicators import Bar

    def fetch_year(sym, year, until):
        return {d: mk.day(sym, d) for d in mk.days if d.year == year and d <= until}

    def fetch_bars(symbols, start, end):
        out = {}
        for s in symbols:
            rows = []
            for d in mk.days:
                if start <= d <= end:
                    x = mk.day(s, d)
                    t0 = datetime.combine(d, time(9, 30), config.ET)
                    rows += [Bar(t0 + timedelta(minutes=k), x.o[k], x.h[k], x.l[k], x.c[k], x.v[k]) for k in range(390)]
            out[s] = rows
        return out

    noise._fetch_year = fetch_year
    noise.fetch_bars = fetch_bars
    noise._fetch_pre = lambda sym, start, end: {d: (mk.day(sym, d).o[0] * 1.002, mk.day(sym, d).o[0] * 0.998, mk.day(sym, d).o[0], 1e5)
                                                for d in mk.days if start.date() <= d <= end.date()}
    noise.market_calendar = lambda start, end: {d: 390 for d in trading_days(max(end, datetime.now(config.ET).date()) + timedelta(days=30))}
    market._fetch_daily = mk.daily
    events.refresh_all = lambda force=False: {"earnings": {}}

    def no(*a, **k):
        raise connections.SetupError("Esto es la demo: aquí no se conecta ninguna cuenta.")
    connections.check_alpaca = connections.tg_call = no


class DemoBroker:
    """Compra y vende al momento a los precios inventados. Los precios siguen moviéndose mientras la demo está abierta."""

    def __init__(self, mk: Market):
        import random
        self.mk, self.rnd = mk, random.Random(4)
        self.px: dict[str, float] = {}
        self.held: dict[str, float] = {}
        self.orders: dict[str, dict] = {}
        self.n = 0

    def _last(self, sym: str) -> float:
        if sym not in self.px:
            self.px[sym] = self.mk.day(sym, self.mk.days[-1]).c[-1]
        return self.px[sym]

    def move(self) -> None:
        """Un paso de mercado: todos los símbolos se mueven a la vez, cada uno según su índice."""
        m = self.rnd.gauss(0, 0.00035)
        own: dict[str, float] = {}
        for s in list(self.px):
            und, lev = self.mk.map.get(s, (s, 1.0))
            if und not in own:
                own[und] = BETAS.get(und, 1.3) * m + self.rnd.gauss(0, 0.00015)
            self.px[s] = max(0.5, self.px[s] * (1 + lev * own[und]))

    def quote(self, sym: str):
        p = self._last(sym)
        half = max(0.01, p * 0.0001)
        return round(p - half, 2), round(p + half, 2)

    def buy(self, sym, qty, bid, ask):
        self.n += 1
        self.held[sym] = round(self.held.get(sym, 0.0) + qty, 6)
        return ask, qty, f"demo-{self.n}"

    def sell(self, sym, qty, bid, ask, urgent=True):
        self.n += 1
        self.held[sym] = round(max(0.0, self.held.get(sym, 0.0) - qty), 6)
        return bid, f"demo-{self.n}"

    # órdenes que se quedan puestas: entran cuando el precio llega
    def place_limit(self, sym, qty, side, price):
        self.n += 1
        self.orders[f"demo-{self.n}"] = {"sym": sym, "qty": qty, "side": side, "price": price, "status": "new", "filled_qty": 0.0}
        return f"demo-{self.n}"

    def place_stop(self, sym, qty, stop_price):
        return self.place_limit(sym, qty, "stop", round(stop_price, 2))

    def order_state(self, oid):
        o = self.orders.get(oid)
        if not o:
            raise RuntimeError("no existe esa orden")
        if o["status"] == "new":
            bid, ask = self.quote(o["sym"])
            if (o["side"] == "buy" and ask <= o["price"]) or (o["side"] == "sell" and bid >= o["price"]) or (o["side"] == "stop" and bid <= o["price"]):
                self.held[o["sym"]] = round(max(0.0, self.held.get(o["sym"], 0.0) + (o["qty"] if o["side"] == "buy" else -o["qty"])), 6)
                o.update(status="filled", filled_qty=o["qty"], fill=bid if o["side"] == "stop" else o["price"])
        return {"status": o["status"], "filled_qty": o["filled_qty"], "price": o.get("fill") or 0.0}

    def cancel_stop(self, oid):
        st = self.order_state(oid)
        if st["status"] == "new":
            self.orders[oid]["status"] = st["status"] = "canceled"
        return st

    def has_position(self, sym):
        return self.held.get(sym, 0.0)

    def positions(self, symbols):
        return {s: q for s, q in self.held.items() if s in symbols and q > 0}

    def check(self):
        return {"status": "demo", "equity": 100000.0, "buying_power": 200000.0, "last_equity": 100000.0, "paper": True}


# ============================================================================= historia inventada

def seed(mk: Market) -> None:
    """La primera vez: unos meses de operaciones sacadas de simular cada bot, con notas y el resumen de los últimos días."""
    import json
    import random

    from . import config, livecheck
    from . import custom_bots as CB
    from . import custom_rules as CR
    from . import noise_rules as R
    from .costs import Costs
    from .noise_live import SPECS, default_cfg
    from .store import Store

    system = Store("system")
    if system.get_meta("demo_seeded"):
        return
    rnd = random.Random(11)
    end = mk.days[-2] if mk.days[-1] == datetime.now(config.ET).date() else mk.days[-1]
    days = [d for d in mk.days if d <= end][-95:]

    def write(store, name, res, spread):
        for t in res["trades"]:
            d = t["day"] if isinstance(t["day"], date) else date.fromisoformat(str(t["day"]))
            t0 = datetime.combine(d, time(9, 30), config.ET)
            buy, sell = round(t["buy"] * (1 + abs(rnd.gauss(0, spread))), 4), round(t["sell"] * (1 - abs(rnd.gauss(0, spread))), 4)
            qty = round(100 / buy, 4)
            tid = store.open_trade({"bot": name, "side": t["side"], "strategy": "demo", "signal": "demo", "signal_key": "noise", "kind": "noise",
                                    "contract": t["etf"], "qty": qty, "buy_time": (t0 + timedelta(minutes=t["k"] + 1)).isoformat(), "buy_price": buy,
                                    "day": d.isoformat(), "und_buy": t.get("und")})
            store.close_trade(tid, {"sell_time": (t0 + timedelta(minutes=t["exit_k"] + 1)).isoformat(), "sell_price": sell,
                                    "held_s": (t["exit_k"] - t["k"]) * 60, "exit_reason": t["reason"], "pnl": round((sell - buy) * qty, 2),
                                    "pnl_pct": sell / buy - 1})
            if rnd.random() < 0.16:
                store.set_journal(tid, rnd.choice(["Entró tarde: el movimiento ya estaba hecho.", "Día de la Fed, mucho ruido.", "Salió justo antes de darse la vuelta."]),
                                  rnd.choice(["fed", "hueco grande", "tendencia", "ruido"]))

    for mode, spec in SPECS.items():
        s, cfg = Store(mode), default_cfg(spec)
        bull, bear = spec["pairs"].get(cfg.leverage, (spec["bull"], spec["bear"]))
        need = [d for d in mk.days if d <= end][-150:]
        und = {d: mk.day(spec["und"], d) for d in need}
        etf = {x: {d: mk.day(x, d) for d in need} for x in (bull, bear) if x}
        write(s, spec["name"], R.simulate(und, etf, bull, bear, days[0], days[-1], cfg, capital=100, compound=False, costs=Costs("realista")), 0.0004)
    for name, tpl, u in (("Ruptura de apertura", "orb", "SPY"), ("Cruce del VWAP", "vwap", "QQQ"), ("Mi idea en pruebas", "rsi", "IWM")):
        b = CB.create(name, tpl, u)
        b = CB.update(b["id"], active=tpl != "rsi")
        r = CR.validate(b["rules"])
        bull, bear = CR.UNDERLYINGS[r["und"]]["pairs"][r["leverage"]]
        need = [d for d in mk.days if d <= end][-150:]
        und = {d: mk.day(r["und"], d) for d in need}
        etf = {x: {d: mk.day(x, d) for d in need} for x in (bull, bear) if x}
        if tpl != "rsi":
            write(Store(b["id"]), name, CR.simulate(und, etf, r, days[0], days[-1], capital=100, compound=False, costs=Costs("realista")), 0.0004)
    for mode, name in [(m, sp["name"]) for m, sp in SPECS.items()] + [(b["id"], b["name"]) for b in CB.load_all() if b["active"]]:
        s = Store(mode)

        class T:  # lo mínimo para comparar real y simulado
            pass
        t = T()
        t.store, t.name = s, name
        for d in days[-8:]:
            live = [x for x in s.trades(d.isoformat(), d.isoformat()) if x["status"] == "closed"]
            sim = [{"k": (int(x["buy_time"][11:13]) - 9) * 60 + int(x["buy_time"][14:16]) - 31, "etf": x["contract"], "buy": round(x["buy_price"] * 0.9996, 4),
                    "sell": round(x["sell_price"] * 1.0003, 4), "exit_k": (int(x["sell_time"][11:13]) - 9) * 60 + int(x["sell_time"][14:16]) - 31,
                    "pnl": round((x["pnl"] or 0) + 0.05, 2), "reason": x["exit_reason"]} for x in live]
            s.set_meta(f"livecheck_{d.isoformat()}", json.dumps(livecheck.compare(t, d, {"trades": sim})))
        from .noise import fetch_bars
        und = SPECS[mode]["und"] if mode in SPECS else CR.validate(CB.get(mode)["rules"])["und"]
        s.save_bars(fetch_bars([und], days[-3], end)[und])
    system.set_meta("demo_seeded", datetime.now(config.ET).isoformat())


# ============================================================================= la demo en marcha

class Engine(threading.Thread):
    """Mueve los precios y hace que los bots compren y vendan de vez en cuando, con el código de verdad."""

    def __init__(self, mk: Market):
        super().__init__(daemon=True, name="demo")
        import random

        from .engine import Bots, Risk, Watchdog
        from .store import Store
        from .telegram import Telegram
        self.mk, self.rnd = mk, random.Random()
        self.system = Store("system")
        self.tg = Telegram(store=self.system)
        self.wd = Watchdog(self.tg, self.system)
        self.broker = DemoBroker(mk)
        self.risk = Risk(self.system)
        self.risk.alert = self.wd.alert
        self.bots = Bots(self.broker, risk=self.risk)
        self.day: date | None = None

    def step(self, now: datetime) -> None:
        from .engine import write_health

        class Clock:
            is_open = True
            next_open = now + timedelta(hours=20)
            next_close = now + timedelta(hours=3)

        self.broker.move()
        new = self.day != now.date()
        if new:
            self.day = now.date()
            self.bots.each(lambda t: t.start_day(self.day, now))
        self.bots.sync_custom(now, self.day)
        for t in self.bots.traders():
            t._today = []
            t.last_und = self.broker.quote(t.und)[0]
        self.bots.each(lambda t: t.on_tick(now, Clock.next_close))
        self.risk.check(now, self.wd.alert)
        self.bots.each(lambda t: t.process_commands(now, True))
        for t in self.bots.traders():
            p = t.position
            if p and (now - p["time"]).total_seconds() > 90 and self.rnd.random() < 0.012:
                t.close(self.rnd.choice(["End of day", "Take profit", "Rule exit"]), now)
            elif not p and t.active and t.trades_today < 25 and self.rnd.random() < 0.008:
                t._open("CALL" if self.rnd.random() < 0.55 or not t.etfs[1] else "PUT", t.last_und, now, f"{now:%H:%M}", t.cfg)
        self.bots.each(lambda t: t.publish_status(now))
        self.wd.refresh_account(self.broker)
        write_health(self.system, self.tg, Clock, now, "paper", now, self.wd)

    def run(self) -> None:
        from . import config
        while True:
            try:
                self.step(datetime.now(config.ET))
            except Exception:  # noqa: BLE001
                import logging
                logging.getLogger("qqqbots").exception("Demo: error en el bucle")
            if os.environ.get("QQQBOTS_DEMO_IDLE") == "1" and _time.time() - last_request > IDLE_MIN * 60:
                os._exit(0)
            _time.sleep(2)


def touch() -> None:
    global last_request
    last_request = _time.time()


def free_port() -> int | None:
    import socket
    for p in PORTS:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    return None


def prepare():
    """Todo listo para servir el panel (sin abrir puerto): mercado, historia y motor."""
    from . import config
    if not config.DEMO:
        raise RuntimeError("la demo solo funciona con su propia configuración")
    mk = Market(datetime.now(config.ET).date())
    install(mk)
    seed(mk)
    return mk


def run(port: int | None = None, open_browser: bool = True) -> None:
    import logging

    import uvicorn

    from .web import create_app
    port = port or free_port()
    if not port:
        print("No hay ningún puerto libre entre 8060 y 8069 para la demo.")
        return
    print("Preparando la demo (la primera vez tarda unos segundos)…", flush=True)
    mk = prepare()
    Engine(mk).start()
    logging.getLogger("qqqbots").info("Demo: http://127.0.0.1:%s", port)
    print(f"Demo de Paper Desk: http://127.0.0.1:{port}  (datos inventados; Ctrl+C para salir)", flush=True)
    if open_browser:
        import webbrowser
        threading.Timer(1.5, webbrowser.open, [f"http://127.0.0.1:{port}"]).start()
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")


# ============================================================================= abrirla desde el panel

_proc = None


def _is_demo(port: int) -> bool:
    import requests
    try:
        return bool(requests.get(f"http://127.0.0.1:{port}/api/v2/version", timeout=1.5).json().get("demo"))
    except Exception:  # noqa: BLE001
        return False


def running() -> int | None:
    import socket
    for p in PORTS:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.2)
            if s.connect_ex(("127.0.0.1", p)) == 0 and _is_demo(p):
                return p
    return None


def launch() -> None:
    """Arranca la demo en otro proceso (sin las claves de este). Se cierra sola si nadie la usa."""
    global _proc
    import subprocess
    if _proc is not None and _proc.poll() is None:
        return  # arrancando
    env = {k: v for k, v in os.environ.items() if k not in SECRETS and not k.startswith("QQQBOTS_")}
    env["QQQBOTS_DEMO_IDLE"] = "1"
    if os.environ.get("QQQBOTS_DEMO_DIR"):
        env["QQQBOTS_DEMO_DIR"] = os.environ["QQQBOTS_DEMO_DIR"]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    _proc = subprocess.Popen([sys.executable, "-m", "qqqbots", "demo", "--no-open"], cwd=str(Path(__file__).resolve().parent.parent), env=env,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
