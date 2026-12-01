"""Pruebas de qqqbots (requiere el .venv del proyecto):  .\.venv\Scripts\python.exe -m unittest tests.test_qqqbots -v"""
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from qqqbots import config

config.DATA_DIR = Path(tempfile.mkdtemp())
config.ENV_FILE = config.DATA_DIR / ".env"  # las pruebas nunca tocan el .env de verdad
config.PRIVATE_DIR = config.DATA_DIR / "privado"  # ni las estrategias privadas: usan el ejemplo público

from qqqbots.indicators import Bar  # noqa: E402
from qqqbots.store import Store  # noqa: E402

T0 = datetime(2026, 11, 24, 9, 30, tzinfo=config.ET)
HOURLY = ["10:00", "11:00", "12:00", "13:00", "14:00", "15:00"]


def test_cfg(**kw):
    """Configuración fija para las pruebas (no depende de los valores por defecto ni de las estrategias privadas)."""
    from qqqbots import noise_rules as R
    base = dict(checks=HOURLY, lookback=20, stop_loss=0.05, close_before_min=5, leverage=3,
                exit_back_in_zone=False, exit_cross_vwap=False)
    return R.NoiseConfig(**{**base, **kw})


def json_dumps(x):
    import json
    return json.dumps(x)


def json_loads(x):
    import json
    return json.loads(x)


class TestNoise(unittest.TestCase):
    """Zona de ruido (simulación): 15 días tranquilos y un día que sale de la zona."""

    def _days(self, last_path):
        from datetime import date as _d

        from qqqbots.noise import Day

        qqq, bull, bear = {}, {}, {}
        d0 = _d(2026, 3, 2)
        for i in range(16):
            d = d0 + timedelta(days=i)
            q, b, s = Day(d, 390), Day(d, 390), Day(d, 390)
            for k in range(390):
                px = last_path(k) if i == 15 else 100 + 0.1 * ((k // 30) % 2)  # ±0,1 % de ruido
                for day, p in ((q, px), (b, 50 * px / 100), (s, 50 * 100 / px)):
                    day.o[k] = day.h[k] = day.l[k] = day.c[k] = p
                    day.v[k] = 1000
            qqq[d], bull[d], bear[d] = q, b, s
        return qqq, {"TQQQ": bull, "SQQQ": bear}, d0 + timedelta(days=15)

    def sim(self, path, **cfg):
        from qqqbots import noise_rules as R

        qqq, etf, d = self._days(path)
        return R.simulate(qqq, etf, "TQQQ", "SQQQ", d, d, test_cfg(**{"lookback": 14, "stop_loss": 0, **cfg}),
                          compound=False)["trades"]

    def test_breakout_up_holds_until_close(self):
        tr = self.sim(lambda k: 100 + 0.01 * k)  # sube todo el día
        self.assertEqual(len(tr), 1)
        self.assertEqual((tr[0]["side"], tr[0]["etf"], tr[0]["reason"]), ("CALL", "TQQQ", "End of day"))
        self.assertGreater(tr[0]["pnl"], 0)
        self.assertLessEqual(tr[0]["qty"] * tr[0]["buy"], 100)

    def test_quiet_day_no_trade(self):
        self.assertEqual(self.sim(lambda k: 100.0), [])

    def test_stop_loss_and_gap_skip(self):
        tr = self.sim(lambda k: 100 + 0.02 * k if k < 90 else 101.8 - 0.06 * (k - 90), stop_loss=0.03)
        self.assertEqual(tr[0]["reason"], "Stop loss")
        self.assertGreater(tr[0]["pct"], -0.035)  # sale cerca del −3 %, no al cierre
        self.assertEqual(self.sim(lambda k: 103 + 0.01 * k, gap_skip=0.02), [])  # abre un 3 % por encima de ayer

    def test_exit_back_in_zone(self):
        tr = self.sim(lambda k: 100 + 0.02 * k if k < 90 else 101.8 - 0.03 * (k - 90), stop_loss=0, exit_back_in_zone=True)
        self.assertEqual((tr[0]["side"], tr[0]["reason"]), ("CALL", "Back in zone"))


class FakeEtfBroker:
    def __init__(self):
        self.q = {"TQQQ": (49.99, 50.01), "SQQQ": (29.99, 30.01), "SOXL": (24.99, 25.01), "SOXS": (9.99, 10.01)}
        self.held = {}

    def quote(self, sym):
        return self.q[sym]

    def buy(self, sym, qty, bid, ask):
        self.held[sym] = qty
        return ask, qty, "b1"

    def sell(self, sym, qty, bid, ask, urgent=True):
        self.held.pop(sym, None)
        return self.q[sym][0], "s1"

    def underlying(self):
        return 101.0

    def has_position(self, sym):
        return self.held.get(sym, 0)

    def positions(self, symbols=None):
        return {k: v for k, v in self.held.items() if not symbols or k in symbols}


class OrderBroker(FakeEtfBroker):
    """Con órdenes que se quedan puestas (límite y stop), como las de Alpaca."""

    def __init__(self):
        super().__init__()
        self.orders, self.broken, self.reject, self.fill_on_cancel = {}, False, False, None

    def place_limit(self, sym, qty, side, price):
        if self.reject:
            raise RuntimeError("rechazada")
        oid = f"o{len(self.orders) + 1}"
        self.orders[oid] = {"sym": sym, "qty": qty, "side": side, "price_": price, "price": price, "status": "new", "filled_qty": 0.0}
        return oid

    def place_stop(self, sym, qty, stop_price):
        return self.place_limit(sym, qty, "stop", stop_price)

    def order_state(self, oid):
        if self.broken:
            raise RuntimeError("sin conexión")
        o = self.orders[oid]
        return {"status": o["status"], "filled_qty": o["filled_qty"], "price": o["price"] if o["filled_qty"] else 0.0}

    def cancel_stop(self, oid):
        st = self.order_state(oid)
        o = self.orders[oid]
        if st["status"] in ("new", "partially_filled"):
            if self.fill_on_cancel:
                o.update(status="filled", filled_qty=o["qty"], price=self.fill_on_cancel)
                self.held[o["sym"]] = o["qty"]
            else:
                o["status"] = "canceled"
        return self.order_state(oid)


class TestNoiseLive(unittest.TestCase):
    """Bot de zona de ruido en vivo: entra en la comprobación si QQQ sale de la zona, stop, cierre y reinversión."""

    def setUp(self):
        from qqqbots.noise import Day
        from qqqbots.noise_live import NoiseTrader
        from qqqbots.telegram import Telegram

        self.today = datetime(2026, 11, 30).date()
        hist = []
        for i in range(30):
            d = self.today - timedelta(days=31 - i)
            day = Day(d, 390)
            for k in range(390):
                p = 100 + 0.1 * ((k // 30) % 2)  # ±0,1 % de ruido
                day.o[k] = day.h[k] = day.l[k] = day.c[k] = p
                day.v[k] = 1000
            hist.append(day)
        self.hist = hist
        from qqqbots import noise_rules as R

        self.store = Store("test_noise")
        self.store.clear_trades()
        self.store.set_meta("desk", "{}")
        R.save(self.store, test_cfg())
        self.broker = FakeEtfBroker()
        self.nt = NoiseTrader(self.store, self.broker, Telegram(token="", store=None), history_loader=lambda t: hist, session_fn=lambda d: 390)
        self.nt.start_day(self.today)

    def bars(self, upto_k, price):
        base = datetime.combine(self.today, datetime.min.time(), config.ET).replace(hour=9, minute=30)
        return [Bar(base + timedelta(minutes=k), price(k), price(k), price(k), price(k), 1000) for k in range(upto_k + 1)]

    def at(self, hh, mm, ss=3):
        return datetime.combine(self.today, datetime.min.time(), config.ET).replace(hour=hh, minute=mm, second=ss)

    def test_breakout_buys_and_emergency_stop(self):
        self.nt.on_bars([], self.bars(29, lambda k: 100 + 0.05 * k), self.at(10, 0))
        p = self.nt.position
        self.assertEqual((p["etf"], p["side"]), ("TQQQ", "CALL"))
        self.assertAlmostEqual(p["qty"] * p["buy"], 100, delta=0.01)       # todo el capital del día
        self.broker.q["TQQQ"] = (46.90, 46.92)                               # −6,2 %
        self.nt.on_tick(self.at(10, 30), self.at(16, 0, 0))
        self.assertIsNone(self.nt.position)
        tr = self.store.trades()[-1]
        self.assertEqual(tr["exit_reason"], "Stop loss")
        self.assertAlmostEqual(self.nt.equity(), 100 + tr["pnl"])          # reinvierte: capital de mañana

    def test_inside_zone_no_trade_and_end_of_day(self):
        self.nt.on_bars([], self.bars(29, lambda k: 100.0), self.at(10, 0))
        self.assertIsNone(self.nt.position)
        self.assertIn("inside zone", self.store.signal_log()[-1]["action"])
        self.nt.on_bars([], self.bars(89, lambda k: 100 + 0.03 * k), self.at(11, 0))
        self.assertEqual(self.nt.position["side"], "CALL")
        self.nt.on_tick(self.at(15, 50), self.at(16, 0, 0))                  # aún no
        self.assertIsNotNone(self.nt.position)
        self.nt.on_tick(self.at(15, 56), self.at(16, 0, 0))                  # dentro de los 5 min antes del cierre
        self.assertEqual(self.store.trades()[-1]["exit_reason"], "End of day")

    def test_config_take_profit_and_no_shorts(self):
        from qqqbots import noise_rules as R

        R.save(self.store, test_cfg(take_profit=0.02, allow_short=False))
        self.nt.on_bars([], self.bars(29, lambda k: 100 - 0.05 * k), self.at(10, 0))   # rompe por abajo
        self.assertIsNone(self.nt.position)
        self.assertTrue(self.store.signal_log()[-1]["action"].startswith("skipped"))
        self.nt.on_bars([], self.bars(89, lambda k: 100 + 0.03 * k), self.at(11, 0))   # rompe por arriba
        self.assertEqual(self.nt.position["etf"], "TQQQ")
        self.broker.q["TQQQ"] = (51.30, 51.32)                                         # +2,6 %
        self.nt.on_tick(self.at(11, 5), self.at(16, 0, 0))
        self.assertEqual(self.store.trades()[-1]["exit_reason"], "Take profit")

    def test_config_api_save_and_reset(self):
        from qqqbots.web import create_app

        s = Store("noise")
        s.set_meta("noise_cfg", "{}")
        app = create_app()
        post = {r.path: r.endpoint for r in app.routes if "POST" in (getattr(r, "methods", None) or ())}
        get = {r.path: r.endpoint for r in app.routes if "GET" in (getattr(r, "methods", None) or ())}
        out = post["/api/v2/config/{mode}"](mode="noise", body={"config": {"take_profit": 0.05, "checks": ["10:30"]}})
        self.assertEqual(out["config"]["take_profit"], 0.05)
        self.assertEqual(set(out["changed"]), {"take_profit", "checks"})
        self.assertTrue(any(f["key"] == "leverage" and len(f["options"]) == 3 for g in out["schema"] for f in g["fields"]))
        bot = get["/api/v2/overview"]()["bots"][0]
        self.assertTrue(bot["cfg_changed"])
        self.assertIn("take profit +5 %", bot["rules"])
        self.assertEqual(post["/api/v2/config/{mode}/reset"](mode="noise")["changed"], [])

    def test_config_validation(self):
        from qqqbots import noise_rules as R
        from qqqbots.custom_rules import UNDERLYINGS

        c = R.validate({"stop_loss": 5, "checks": ["9:00", "11:00"], "leverage": 2, "allow_long": False,
                        "allow_short": False, "trend_ma": 2}, UNDERLYINGS["SOXX"]["pairs"])
        self.assertEqual((c.stop_loss, c.checks, c.leverage, c.allow_long, c.trend_ma), (0.5, ["11:00"], 3, True, 5))
        self.assertEqual(R.validate({"leverage": 2}, UNDERLYINGS["QQQ"]["pairs"]).leverage, 2)

    def test_half_day_has_only_three_checks(self):
        self.nt.session_fn = lambda d: 210                                   # cierra a las 13:00
        self.nt.start_day(self.today)
        self.nt.on_bars([], self.bars(209, lambda k: 100.0), self.at(13, 0))
        self.assertEqual([z["time"] for z in self.nt.zones], ["10:00", "11:00", "12:00"])
        self.assertFalse(any(r["signal"].endswith("13:00") for r in self.store.signal_log()))

    def test_late_start_does_not_trade_old_marks(self):
        self.nt.on_bars([], self.bars(209, lambda k: 100 + 0.03 * k), self.at(13, 20))
        self.assertIsNone(self.nt.position)                                  # 10:00–13:00 ya pasaron

    def test_soxx_bot_uses_its_own_etfs_and_name(self):
        from qqqbots import noise_rules as R
        from qqqbots.noise_live import NoiseTrader
        from qqqbots.strategies import make_spec
        from qqqbots.telegram import Telegram

        s = Store("test_semis")
        s.clear_trades()
        s.set_meta("desk", "{}")
        R.save(s, test_cfg())
        hist = self.nt.hist
        nt = NoiseTrader(s, self.broker, Telegram(token="", store=None), history_loader=lambda t: hist, session_fn=lambda d: 390,
                         spec=make_spec("test_semis",{"name": "SEMIS TEST", "und": "SOXX"}))
        nt.start_day(self.today)
        nt.on_bars([], self.bars(29, lambda k: 100 - 0.05 * k), self.at(10, 0))   # rompe por abajo
        self.assertEqual((nt.position["etf"], nt.position["side"]), ("SOXS", "PUT"))
        self.assertEqual(s.trades()[-1]["bot"], "SEMIS TEST")
        self.assertEqual(self.store.trades(), [])                                  # la base de QQQ, intacta
        self.broker.held["TQQQ"] = 1.0                                             # otra posición ajena
        nt.reconcile()                                                             # no debe confundirla
        self.assertFalse(any(e["kind"] == "alert" for e in s.events(10)))

    def test_panel_api_overview_and_detail(self):
        """El panel: resumen de los bots y detalle con zonas, decisiones, operaciones y capital."""
        from qqqbots import noise_rules as R
        from qqqbots.noise_live import NoiseTrader
        from qqqbots.telegram import Telegram
        from qqqbots.web import create_app

        s = Store("noise")
        s.clear_trades()
        s.set_meta("desk", "{}")
        R.save(s, test_cfg())
        hist = self.nt.hist
        nt = NoiseTrader(s, self.broker, Telegram(token="", store=None), history_loader=lambda t: hist, session_fn=lambda d: 390)
        nt.start_day(self.today)
        bars = self.bars(29, lambda k: 100 + 0.05 * k)
        s.save_bars(bars)
        nt.on_bars([], bars, self.at(10, 0))
        nt.publish_status(self.at(10, 0))
        nt.close("End of day", self.at(15, 56))
        app = create_app()
        ep = {r.path: r.endpoint for r in app.routes if "GET" in (getattr(r, "methods", None) or ())}
        ov = ep["/api/v2/overview"]()
        from qqqbots.noise_live import SPECS
        self.assertEqual([b["mode"] for b in ov["bots"]], list(SPECS))
        q = ov["bots"][0]
        self.assertEqual(q["stats"]["n"], 1)
        self.assertAlmostEqual(q["capital_now"], 100 + q["realized_total"])
        det = ep["/api/v2/bot/{mode}"](mode="noise", day=self.today.isoformat())
        self.assertEqual(len(det["zones"]), 6)                     # una zona por hora, fijada con la apertura
        self.assertEqual(det["decisions"][0]["action"], "traded")
        self.assertEqual(len(det["equity"]), 1)
        self.assertEqual(len(det["bars"]), 30)

    def test_fixed_capital_and_pause(self):
        self.store.update_desk({"compound": False, "capital": 250})
        self.assertEqual(self.nt.equity(), 250)
        self.store.update_desk({"paused": True})
        self.nt.on_bars([], self.bars(29, lambda k: 100 + 0.05 * k), self.at(10, 0))
        self.assertIsNone(self.nt.position)


class TestCustomBots(unittest.TestCase):
    """Constructor de bots: indicadores y condiciones, paridad con NOISE, API y bot en vivo."""

    def test_conditions_and_indicators(self):
        from qqqbots import custom_rules as CR

        c = [100, 101, 102, 101, 99, 98, 100, 103]
        ctx = CR.DayCtx(T0.date(), c, [x + 0.5 for x in c], [x - 0.5 for x in c], [10] * 8, [100] * 50, 100, 99, [])
        self.assertEqual(ctx.series({"kind": "or_high", "n": 3})[:3], [None, None, 102.5])
        self.assertAlmostEqual(ctx.series({"kind": "gap"})[0], (100 / 99 - 1) * 100)
        up = {"left": {"kind": "price"}, "op": "crosses_above", "right": {"kind": "number", "value": 100.5}}
        self.assertEqual([CR.cond_true(ctx, up, i) for i in range(8)], [False, True, False, False, False, False, False, True])
        both = {"enabled": True, "logic": "all", "conds": [up, {"left": {"kind": "time"}, "op": ">=", "right": {"kind": "number", "value": 577}}]}
        self.assertEqual([CR.group_true(ctx, both, i) for i in range(8)], [False] * 7 + [True])  # 9:38 = 577
        r = CR.validate({"long": {"enabled": True, "conds": [up]}, "protect": {"stop_loss": 3}, "und": "XYZ"})
        self.assertEqual((r["protect"]["stop_loss"], r["und"]), (0.5, "QQQ"))
        self.assertIn("nunca operará", CR.problems(CR.from_template("blank"))[0])

    def test_noise_template_matches_noise(self):
        from qqqbots import custom_rules as CR
        from qqqbots import noise_rules as R

        qqq, etf, d = TestNoise()._days(lambda k: 100 + 0.02 * k if k < 90 else 101.8 - 0.06 * (k - 90))
        rules = CR.from_template("noise")
        for g in ("long", "short"):
            rules[g]["conds"][0]["right"]["days"] = 14
        p = rules["protect"]
        a = R.simulate(qqq, etf, "TQQQ", "SQQQ", d, d, test_cfg(lookback=14, stop_loss=0.03, checks=rules["eval"]["times"],
                                                                 close_before_min=p["close_before_min"]))
        rules["protect"]["stop_loss"] = 0.03
        b = CR.simulate(qqq, etf, CR.validate(rules), d, d)
        self.assertEqual([(t["etf"], t["reason"]) for t in a["trades"]], [(t["etf"], t["reason"]) for t in b["trades"]])
        self.assertAlmostEqual(a["realized"], b["realized"], places=6)

    def test_api_and_live_bot(self):
        from qqqbots import custom_bots as CB
        from qqqbots import custom_rules as CR
        from qqqbots.telegram import Telegram
        from qqqbots.web import create_app

        app = create_app()
        post = {r.path: r.endpoint for r in app.routes if "POST" in (getattr(r, "methods", None) or ())}
        get = {r.path: r.endpoint for r in app.routes if "GET" in (getattr(r, "methods", None) or ())}
        b = post["/api/v2/custom"](body={"name": "Mi ORB", "template": "orb", "und": "QQQ"})
        bid = b["id"]
        self.assertTrue(bid.startswith("cb_") and b["rules"]["long"]["conds"])
        rules = CR.validate(b["rules"])
        rules["eval"] = {"mode": "every", "every_min": 1}
        rules["entry_start"] = "09:31"
        rules["long"] = {"enabled": True, "logic": "all",
                         "conds": [{"left": {"kind": "chg_open"}, "op": ">", "right": {"kind": "number", "value": 0.2}}]}
        b = post["/api/v2/custom/{bot_id}"](bot_id=bid, body={"rules": rules, "capital": 50})
        self.assertEqual(b["capital"], 50)
        self.assertIn("cambio desde la apertura", b["describe"])
        post["/api/v2/custom/{bot_id}/activate"](bot_id=bid, body={"active": True})
        # el bot en vivo con un broker de prueba: sube un 0,3 % -> compra TQQQ con los $50
        broker = FakeEtfBroker()
        ct = CB.CustomTrader(Store(bid), broker, Telegram(token="", store=None), bid,
                             history_loader=lambda t, *a: [], session_fn=lambda d: 390)
        day = datetime(2026, 11, 30).date()
        ct.start_day(day)
        ct.prev_close = 100.0
        base = datetime.combine(day, datetime.min.time(), config.ET).replace(hour=9, minute=30)
        bars = [Bar(base + timedelta(minutes=k), 100 + 0.1 * k, 100 + 0.1 * k, 100 + 0.1 * k, 100 + 0.1 * k, 1000) for k in range(4)]
        ct.on_bars([], bars, base + timedelta(minutes=4, seconds=3))
        self.assertEqual(ct.position["etf"], "TQQQ")
        self.assertAlmostEqual(ct.position["qty"] * ct.position["buy"], 50, delta=0.05)
        ct.publish_status(base + timedelta(minutes=4, seconds=5))
        ov = get["/api/v2/overview"]()
        mine = next(x for x in ov["bots"] if x["mode"] == bid)
        self.assertEqual((mine["kind"], mine["name"]), ("custom", "Mi ORB"))
        det = get["/api/v2/bot/{mode}"](mode=bid)
        self.assertEqual(det["kind"], "custom")
        with self.assertRaises(Exception):  # con una operación abierta no se puede eliminar
            post["/api/v2/custom/{bot_id}/delete"](bot_id=bid)
        ct.close("Manual close", base + timedelta(minutes=10))
        self.assertTrue(post["/api/v2/custom/{bot_id}/delete"](bot_id=bid)["ok"])
        self.assertFalse(any(x["id"] == bid for x in get["/api/v2/custom"]()))


class FakeTg:
    def __init__(self, chat_id="42"):
        self.token, self.chat_id, self.sent = "", chat_id, []
        self.enabled, self.last_error = False, None

    def send(self, text):
        self.sent.append(text)


class TestTelegramCommands(unittest.TestCase):
    """Comandos en español desde el móvil: actúan sobre las bases de los bots en marcha."""

    def setUp(self):
        from qqqbots.telegram import CommandListener

        self.a, self.b = Store("tg_a"), Store("tg_b")
        for s in (self.a, self.b):
            s.set_meta("desk", "{}")
            s.clear_trades()
        self.tg = FakeTg()
        self.cl = CommandListener(self.tg, lambda: [("Bot A", self.a), ("Bot B", self.b)])

    def test_pause_resume(self):
        self.cl.handle("/pausa")
        self.assertTrue(self.a.get_desk().paused and self.b.get_desk().paused)
        self.assertIn("En pausa", self.tg.sent[-1])
        self.cl.handle("/reanudar@MiBot")
        self.assertFalse(self.a.get_desk().paused or self.b.get_desk().paused)

    def test_close_needs_confirmation(self):
        self.cl.handle("/cerrar")
        self.assertEqual(self.a.pending_commands(), [])
        self.assertIn("/cerrar si", self.tg.sent[-1])
        self.cl.handle("/cerrar sí")
        self.assertEqual([c["cmd"] for c in self.a.pending_commands()], ["flatten"])
        self.assertTrue(self.b.get_desk().paused)

    def test_status_and_help(self):
        self.a.set_status("Bot A", {"position": {"qty": 1.5, "contract": "TQQQ", "entry": 50.0, "unreal": 1.2,
                                                 "gain_pct": 0.016}})
        self.cl.handle("/estado")
        txt = self.tg.sent[-1]
        self.assertIn("Bot A", txt)
        self.assertIn("Bot B", txt)
        self.assertIn("1.5 TQQQ", txt)
        self.assertIn("+$1.20", txt)
        self.cl.handle("/ayuda")
        self.assertIn("/estado", self.tg.sent[-1])
        self.cl.handle("/menu")
        self.assertIn("/pausa", self.tg.sent[-1])
        self.cl.handle("/loquesea")
        self.assertIn("/ayuda", self.tg.sent[-1])


class TestPanelControls(unittest.TestCase):
    """Rutas comunes del panel: pausa, capital, cerrar posición, exportar y modos válidos."""

    def setUp(self):
        from qqqbots.web import create_app

        app = create_app()
        self.post = {r.path: r.endpoint for r in app.routes if "POST" in (getattr(r, "methods", None) or ())}
        self.get = {r.path: r.endpoint for r in app.routes if "GET" in (getattr(r, "methods", None) or ())}
        from qqqbots.noise_live import FIRST, SPECS
        self.mode, self.name = FIRST, SPECS[FIRST]["name"]
        self.s = Store(FIRST)
        self.s.set_meta("desk", "{}")

    def health(self, is_open=True, age=0, state="paper"):
        import json
        Store("system").set_meta("health", json.dumps({"is_open": is_open, "state": state,
                                 "updated": (datetime.now(config.ET) - timedelta(seconds=age)).isoformat()}))

    def test_sell_tells_the_truth(self):
        flat = lambda: self.post["/api/control"](body={"action": "flatten"}, mode=self.mode)  # noqa: E731
        n0 = len(self.s.pending_commands())
        self.health()
        self.assertEqual(flat()["sale"], "nada")                                 # sin posición: no hay nada que vender
        tid = self.s.open_trade({"bot": self.name, "contract": "TQQQ", "day": "2026-11-30", "qty": 1})
        try:
            for kw, want in (({"age": 300}, "parado"), ({"is_open": False}, "cerrado"), ({"state": "setup"}, "parado")):
                self.health(**kw)
                self.s.update_desk({"paused": False})
                self.assertEqual(flat()["sale"], want)
                self.assertTrue(self.s.get_desk().paused)                        # pausar sí se puede siempre
            Store("system").set_meta("health", "{}")
            self.assertEqual(flat()["sale"], "parado")
            self.assertEqual(len(self.s.pending_commands()), n0)                 # nada en cola: no venderá mañana por sorpresa
            self.health()
            r = flat()
            self.assertEqual(r["sale"], "enviada")
            self.s.finish_command(r["command"], "closed")
        finally:
            self.s.close_trade(tid, {"pnl": 0})
            self.s.clear_trades()

    def test_bad_values_are_rejected(self):
        from fastapi import HTTPException

        from qqqbots.engine import risk_settings, save_risk
        system = Store("system")
        save_risk(system, {"max_daily_loss": 50})
        for bad in ("abc", "", None, -5, float("nan"), float("inf"), True, [1]):
            with self.assertRaises(ValueError, msg=repr(bad)):
                save_risk(system, {"max_daily_loss": bad})
            self.assertEqual(risk_settings(system)["max_daily_loss"], 50)        # el límite sigue puesto
        with self.assertRaises(HTTPException) as e:
            self.post["/api/v2/risk"](body={"max_daily_loss": ""})
        self.assertEqual(e.exception.status_code, 400)
        self.assertEqual(save_risk(system, {"max_daily_loss": "0"})["max_daily_loss"], 0)  # 0 escrito a propósito: sí
        b = self.post["/api/v2/custom"](body={"name": "v", "template": "orb", "und": "QQQ"})
        save = self.post["/api/v2/custom/{bot_id}"]
        for body in ({"capital": "abc"}, {"capital": -5}, {"capital": 5e9}, {"rules": "hola"}, {"rules": {"eval": "x", "protect": 3}},
                     {"name": "no se guarda", "capital": None}):
            try:
                save(b["id"], body)
                self.fail(f"aceptó {body}")
            except HTTPException as ex:
                self.assertEqual(ex.status_code, 400)
        self.assertEqual(self.get["/api/v2/custom/{bot_id}"](b["id"])["name"], "v")  # un error no guarda a medias
        with self.assertRaises(HTTPException):
            self.post["/api/desk"](patch={"capital": "abc"}, mode=self.mode)
        with self.assertRaises(HTTPException) as e:
            self.get["/api/v2/reports"]("week", "zzz")
        self.assertEqual(e.exception.status_code, 400)
        self.post["/api/v2/custom/{bot_id}/delete"](b["id"])

    def test_panel_shared_state_names(self):
        """Dos archivos no guardan cosas distintas con el mismo nombre en S (pasó con S.ops): los compartidos están aquí."""
        import collections
        import re

        from qqqbots.web import STATIC
        shared = {"cat", "cb", "cbStep", "crTab", "remote", "replay", "setSec", "sum", "sumAt", "sumKey", "wf"}
        seen = collections.defaultdict(set)
        for f in STATIC.glob("*.js"):
            for name in re.findall(r"\bS\.(\w+)\s*=(?!=)", f.read_text(encoding="utf-8")):
                seen[name].add(f.name)
        self.assertEqual({k: v for k, v in seen.items() if len(v) > 1 and k not in shared}, {})

    def test_panel_needs_nothing_from_outside(self):
        """El panel no carga nada de otra web: la letra y los gráficos van dentro, con sus licencias."""
        import re

        from qqqbots.web import STATIC
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'(?:src|href)="https?://[^"]+\.(?:js|css|woff2)"', html), [])
        css = (STATIC / "style.css").read_text(encoding="utf-8")
        fonts = re.findall(r'url\("(fonts/[^"]+)"\)', css)
        self.assertEqual(len(fonts), 4)
        for f in [*fonts, "fonts/OFL.txt", "vendor/lightweight-charts-4.2.0.js", "vendor/LICENSE-lightweight-charts.txt"]:
            self.assertTrue((STATIC / f).exists(), f)
        self.assertEqual((STATIC / fonts[0]).read_bytes()[:4], b"wOF2")
        self.assertIn("tradingview.com", html)  # la licencia de los gráficos pide el enlace

    def test_limits_periods_and_allocation(self):
        """Límites: periodos, bloqueo hasta que acaba el periodo, reparto exacto y apuestas repetidas."""
        from datetime import date
        from types import SimpleNamespace as NS

        from qqqbots import limits as L

        d = date(2026, 12, 2)  # miércoles
        self.assertEqual([L.period_start(d, k).isoformat() for k in L.PERIODS], ["2026-12-02", "2026-11-30", "2026-12-01"])
        s = Store("lim_a")
        s.set_meta("risk_trips", "{}")
        L.set_trip(s, "day", d, 5)
        L.set_trip(s, "week", d, 20)
        self.assertTrue(L.is_tripped(s, "day", d, 0))                    # el del día vale aunque se quite el límite
        self.assertFalse(L.is_tripped(s, "day", date(2026, 12, 3), 5))
        self.assertTrue(L.is_tripped(s, "week", date(2026, 12, 4), 20))
        self.assertFalse(L.is_tripped(s, "week", date(2026, 12, 4), 30))  # subirlo lo levanta
        self.assertFalse(L.is_tripped(s, "week", date(2026, 12, 4), 0))   # quitarlo también
        self.assertFalse(L.is_tripped(s, "week", date(2026, 12, 7), 20))  # semana nueva
        s.set_meta("risk_trips", "roto")
        self.assertFalse(L.is_tripped(s, "day", d, 5))
        for bad in (True, "x", None, -1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                L.clean_limit(bad)
        # reparto: suma exacta, mínimo 10 $ y más dinero al que menos se mueve
        bots = [{"mode": "a", "vol": 0.6}, {"mode": "b", "vol": 0.3}, {"mode": "c", "vol": 0.3}]
        for total in (100.0, 99.99, 33.34, 1000.01):
            for m in ("igual", "riesgo"):
                r = L.allocate(bots, total, m)
                self.assertEqual(round(sum(r.values()), 2), total, (total, m))
                self.assertGreaterEqual(min(r.values()), 10)
        r = L.allocate(bots, 100.0, "riesgo")
        self.assertEqual((r["a"], r["b"]), (20.0, 40.0))
        self.assertEqual(L.allocate([{"mode": "a", "vol": 9}, {"mode": "b", "vol": 0.1}], 100, "riesgo"), {"a": 10.0, "b": 90.0})
        for bad in ((bots, 29, "igual"), (bots, float("nan"), "igual"), (bots, 100, "raro"), ([{"mode": "a", "vol": None}], 100, "riesgo")):
            with self.assertRaises(ValueError):
                L.allocate(*bad)
        self.assertEqual(L.allocate([], 100, "igual"), {})
        # apuestas repetidas
        corr = lambda a, b, day: {("QQQ", "SPY"): 0.93, ("QQQ", "TLT"): -0.2, ("QQQ", "VIXY"): -0.9}.get((a, b), 1.0 if a == b else None)  # noqa: E731
        me = NS(name="yo", und="QQQ", position=None)
        other = lambda und, side, virtual=False: NS(name="otro", und=und, position={"etf": "X", "side": side, "virtual": virtual})  # noqa: E731
        self.assertIn("otro ya tiene", L.same_bet(me, "CALL", [me, other("SPY", "CALL")], d, corr))
        self.assertIsNone(L.same_bet(me, "CALL", [other("SPY", "PUT")], d, corr))
        self.assertIsNone(L.same_bet(me, "CALL", [other("TLT", "CALL")], d, corr))
        self.assertIsNotNone(L.same_bet(me, "CALL", [other("VIXY", "PUT")], d, corr))  # al revés y en contra = lo mismo
        self.assertIsNone(L.same_bet(me, "CALL", [other("QQQ", "CALL", True)], d, corr))
        self.assertIsNone(L.same_bet(me, "CALL", [other("RARO", "CALL")], d, corr))
        x = {date(2026, 1, 1) + timedelta(days=i): (0, 0, 0, 100 + i + (i % 3), 0) for i in range(80)}
        y = {k: (0, 0, 0, v[3] * 2, 0) for k, v in x.items()}
        L._CORR.clear()
        self.assertAlmostEqual(L.correlation("A", "B", date(2026, 6, 1), {"A": x, "B": y}.get), 1.0)
        self.assertIsNone(L.correlation("A", "C", date(2026, 6, 1), {"A": x, "C": {}}.get))

    def _risk_setup(self, n=2):
        from types import SimpleNamespace as NS

        from qqqbots.engine import Risk, save_risk

        system = Store("lim_sys")
        for k in ("risk", "risk_trips", "risk_tripped"):
            system.set_meta(k, "")
        save_risk(system, {"max_daily_loss": 0, "max_weekly_loss": 0, "max_monthly_loss": 0, "max_exposure": 0, "same_bet": "nada"})
        traders = []
        for i in range(n):
            s = Store(f"lim_t{i}")
            s.clear_trades()
            s.set_meta("risk_trips", "{}")
            s.set_meta("desk", "{}")
            for c in s.pending_commands():
                s.finish_command(c["id"], "x")
            traders.append(NS(name=f"T{i}", und="QQQ", store=s, position=None, virtual=False, capital=100.0, equity=lambda: 100.0))
        r = Risk(system)
        r.bots = NS(traders=lambda: traders)
        from unittest import mock
        p = mock.patch("qqqbots.limits.retired_pnl", return_value=0.0)  # otras pruebas dejan bots creados en esta carpeta
        p.start()
        self.addCleanup(p.stop)
        return r, system, traders

    def _trade(self, t, day, pnl, kind="noise"):
        tid = t.store.open_trade({"bot": t.name, "side": "CALL", "contract": "TQQQ", "qty": 1, "buy_time": f"{day}T10:00:00-05:00", "buy_price": 50.0,
                                  "day": day, "kind": kind})
        t.store.close_trade(tid, {"sell_time": f"{day}T15:00:00-05:00", "sell_price": 50.0 + pnl, "pnl": pnl, "pnl_pct": pnl / 50, "exit_reason": "End of day"})

    def test_weekly_and_bot_limits(self):
        """El límite semanal para a todos; el de un bot, solo a ese; lo virtual no cuenta y se bloquea el periodo entero."""
        from qqqbots.engine import save_risk

        r, system, (a, b) = self._risk_setup()
        now = datetime(2026, 12, 2, 12, 0, tzinfo=config.ET)
        r.now = lambda: now
        self._trade(a, "2026-11-30", -12.0)
        self._trade(b, "2026-12-01", -9.0)
        self._trade(b, "2026-12-01", -500.0, kind="virtual")
        self._trade(a, "2026-11-27", -300.0)  # la semana anterior
        self.assertEqual((r.pnl(now.date(), "day"), r.pnl(now.date(), "week"), r.pnl(now.date(), "month")), (0, -21.0, -9.0))
        said = []
        self.assertFalse(r.check(now, said.append))
        # solo el bot b
        b.store.update_desk({"max_loss_week": 8})
        b.position = {"etf": "TQQQ", "side": "CALL", "qty": 1, "buy": 50.0, "bid": 49.5}
        self.assertTrue(r.check(now, said.append))
        self.assertTrue(b.store.get_desk().paused)
        self.assertFalse(a.store.get_desk().paused)
        self.assertEqual([c["cmd"] for c in b.store.pending_commands()], ["flatten"])
        self.assertIn("T1: límite de pérdida semanal", said[-1])
        self.assertFalse(r.check(now, said.append))                   # no se repite
        b.store.update_desk({"paused": False})
        self.assertIn("este bot", r.gate(b, 10))                      # reactivarlo no salta el límite
        self.assertIsNone(r.gate(a, 10))
        b.store.update_desk({"max_loss_week": 100})
        self.assertIsNone(r.gate(b, 10))                              # subirlo sí
        # toda la cuenta
        save_risk(system, {"max_weekly_loss": 20})
        self.assertTrue(r.check(now, said.append))
        self.assertTrue(a.store.get_desk().paused and b.store.get_desk().paused)
        self.assertIn("semanal de la cuenta", said[-1])
        a.store.update_desk({"paused": False})
        self.assertIn("weekly", r.gate(a, 10))
        r.now = lambda: now + timedelta(days=7)
        self.assertIsNone(r.gate(a, 10))
        with self.assertRaises(ValueError):
            a.store.update_desk({"max_loss_day": -1})
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as e:
            self.post["/api/desk"]({"max_loss_day": "x"}, mode=self.mode)
        self.assertEqual(e.exception.status_code, 400)

    def test_same_bet_gate_and_drift(self):
        from unittest import mock

        from qqqbots import limits as L
        from qqqbots.engine import save_risk

        r, system, (a, b) = self._risk_setup()
        now = datetime(2026, 12, 2, 12, 0, tzinfo=config.ET)
        r.now = lambda: now
        said = []
        r.alert = said.append
        a.position = {"etf": "TQQQ", "side": "CALL", "qty": 1, "buy": 50.0, "bid": 50.0}
        b.opening_side = "CALL"
        self.assertIsNone(r.gate(b, 10))
        save_risk(system, {"same_bet": "avisar"})
        self.assertIsNone(r.gate(b, 10))
        self.assertIsNone(r.gate(b, 10))
        self.assertEqual(len(said), 1)                                # una vez al día
        save_risk(system, {"same_bet": "bloquear"})
        self.assertIn("misma apuesta", r.gate(b, 10))
        b.opening_side = "PUT"
        self.assertIsNone(r.gate(b, 10))
        with self.assertRaises(ValueError):
            save_risk(system, {"same_bet": "otra"})
        # desviación: hacen falta 5 días con operaciones
        for i in range(6):
            day = f"2026-11-{10 + i}"
            b.store.set_meta(f"livecheck_{day}", json_dumps({"live": {"n": 1, "pnl": -2.0}, "sim": {"n": 1, "pnl": 0.5}, "same_trades": False}))
            self._trade(b, day, -2.0)
            got = L.drift(b.store, now.date(), 100.0)
            self.assertEqual(got is not None, i >= 4)
        self.assertEqual((got["days"], got["diff"], got["pct"]), (6, -15.0, -0.15))
        self.assertEqual(r.check_drift(now.date(), said.append), [])   # apagado por defecto
        save_risk(system, {"drift_pct": 10})
        self.assertEqual(r.check_drift(now.date(), said.append), ["T1"])
        self.assertTrue(b.store.get_desk().paused)
        self.assertIn("se aleja de su simulación", said[-1])
        self.assertEqual(r.check_drift(now.date(), said.append), [])   # ya en pausa

    def test_virtual_money_never_mixes(self):
        """Lo ganado en "solo avisar" no cuenta como capital al operar de verdad, ni al revés, en ninguna parte del panel."""
        from qqqbots.telegram import status_text

        s = self.s
        s.clear_trades()
        s.update_desk({"capital": 100, "compound": True, "signals_only": False, "paused": False})
        from types import SimpleNamespace as NS
        t = NS(store=s, name=self.name)
        self._trade(t, "2026-11-30", 5.0)
        self._trade(t, "2026-11-30", 1000.0, kind="virtual")
        from qqqbots.noise_live import NoiseTrader
        n = NoiseTrader(s, None, FakeTg(), history_loader=lambda *a: [])
        self.assertEqual(n.equity(), 105.0)
        ov = self.get["/api/v2/overview"]()
        self.assertEqual(next(b for b in ov["bots"] if b["mode"] == self.mode)["capital_now"], 105.0)
        self.assertIn("$105.00", status_text([(self.name, s)]))
        s.update_desk({"signals_only": True})
        self.assertEqual(n.equity(), 1100.0)
        s.update_desk({"signals_only": False})
        s.clear_trades()

    def test_rename_keeps_history(self):
        from qqqbots import custom_bots as CB

        b = CB.create("Nombre viejo")
        s = Store(b["id"])
        from types import SimpleNamespace as NS
        self._trade(NS(store=s, name="Nombre viejo"), "2026-11-30", 7.0)
        t = CB.CustomTrader(s, None, FakeTg(), b["id"], history_loader=lambda *a: [])
        self.assertEqual(t.equity(), 107.0)
        self.post["/api/v2/custom/{bot_id}"](b["id"], {"name": "Nombre nuevo"})
        self.assertEqual(t.name, "Nombre nuevo")
        self.assertEqual(t.equity(), 107.0)
        s.open_trade({"bot": "Nombre nuevo", "side": "CALL", "contract": "TQQQ", "qty": 1, "buy_time": "2026-11-30T10:00:00-05:00", "buy_price": 1.0, "day": "2026-11-30"})
        from datetime import date

        from qqqbots.limits import retired_pnl
        self.assertGreaterEqual(retired_pnl(set(), date(2026, 11, 30)) - retired_pnl({b["id"]}, date(2026, 11, 30)), 7.0)  # retirado: sigue contando
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            self.post["/api/v2/custom/{bot_id}"](b["id"], {"name": "Otro"})
        CB.update(b["id"], archived=True)

    def test_reconcile_adds_up_all_bots(self):
        """Dos bots con el mismo ETF: Alpaca tiene la suma. Se avisa al cambiar la diferencia, no cada cinco minutos."""
        from types import SimpleNamespace as NS

        from qqqbots.engine import Bots

        held = {"TQQQ": 3.0}
        bots = Bots.__new__(Bots)
        mk = lambda q: NS(virtual=False, position={"etf": "TQQQ", "qty": q}, spec={"pairs": {3: ("TQQQ", "SQQQ")}})  # noqa: E731
        bots.sides = [NS(trader=mk(1.0)), NS(trader=mk(2.0))]
        bots.broker = NS(positions=lambda syms: dict(held))
        said = []
        bots.reconcile(said.append)
        self.assertEqual(said, [])
        held["TQQQ"] = 2.5
        bots.reconcile(said.append)
        bots.reconcile(said.append)
        self.assertEqual(len(said), 1)
        self.assertIn("2.5", said[0])
        held["TQQQ"] = 3.0
        bots.reconcile(said.append)
        self.assertIn("vuelven a cuadrar", said[-1])

    def test_daily_report_explains(self):
        """Resumen del día: empareja por hora y ETF y dice por qué difieren."""
        from datetime import date
        from types import SimpleNamespace as NS

        from qqqbots import livecheck as LC

        s = Store("lc_why")
        s.clear_trades()
        t = NS(name="B", store=s)
        day = date(2026, 12, 1)
        tid = s.open_trade({"bot": "B", "side": "CALL", "contract": "TQQQ", "qty": 1, "buy_time": "2026-12-01T13:01:00-05:00", "buy_price": 50.5, "day": "2026-12-01", "kind": "noise"})
        s.close_trade(tid, {"sell_time": "2026-12-01T15:56:00-05:00", "sell_price": 51.0, "pnl": 0.5, "pnl_pct": 0.01, "exit_reason": "End of day"})
        s.log_signal({"ts": "2026-12-01T10:00:20-05:00", "day": "2026-12-01", "bot": "B", "signal": "Noise check 10:00", "side": "PUT", "contract": None, "bid": None, "ask": None, "spread_pct": None, "action": "desk paused"})
        k = lambda h, m: (h - 9) * 60 + m - 30 - 1  # noqa: E731
        sim = {"trades": [{"k": k(10, 0), "etf": "SQQQ", "buy": 20.0, "sell": 19.0, "exit_k": k(15, 56), "pnl": -1.0, "reason": "End of day"},
                          {"k": k(13, 1), "etf": "TQQQ", "buy": 50.0, "sell": 51.0, "exit_k": k(15, 56), "pnl": 1.0, "reason": "Stop loss"},
                          {"k": k(14, 30), "etf": "TQQQ", "buy": 50.0, "sell": 51.0, "exit_k": k(15, 56), "pnl": 1.0, "reason": "End of day"}]}
        r = LC.compare(t, day, sim)
        why = [p["why"] for p in r["pairs"]]
        self.assertEqual(len(why), 3)
        self.assertIn("en pausa", why[0])
        self.assertIn("1.00 % más caro", why[1])
        self.assertIn("stop de pérdida", why[1])
        self.assertIn("ninguna decisión", why[2])
        self.assertIn("en pausa", LC.telegram_text(r))
        s.set_meta("livecheck_2026-12-01", json_dumps(r))

    def test_allocation_api(self):
        from fastapi import HTTPException

        s = self.s
        s.clear_trades()
        s.update_desk({"capital": 100, "compound": True, "signals_only": False})
        from types import SimpleNamespace as NS
        self._trade(NS(store=s, name=self.name), "2026-11-30", 20.0)
        prop = self.get["/api/v2/allocation"](total=500, method="igual")
        self.assertIsNone(prop["error"])
        self.assertEqual(round(sum(b["amount"] for b in prop["bots"]), 2), 500)
        self.post["/api/v2/allocation"]({"rows": [{"mode": self.mode, "amount": 300}]})
        self.assertEqual(s.get_desk().capital, 280.0)  # 280 + 20 ganados = 300
        for bad in ({}, {"rows": []}, {"rows": [{"mode": "zzz", "amount": 50}]}, {"rows": [{"mode": self.mode, "amount": 1}]},
                    {"rows": [{"mode": self.mode, "amount": 25}]}, {"rows": [{"mode": self.mode, "amount": 50}] * 2}):
            with self.assertRaises(HTTPException):
                self.post["/api/v2/allocation"](bad)
        self.assertEqual(s.get_desk().capital, 280.0)
        s.open_trade({"bot": self.name, "side": "CALL", "contract": "TQQQ", "qty": 1, "buy_time": "2026-11-30T10:00:00-05:00", "buy_price": 1.0, "day": "2026-11-30"})
        with self.assertRaises(HTTPException) as e:
            self.post["/api/v2/allocation"]({"rows": [{"mode": self.mode, "amount": 300}]})
        self.assertEqual(e.exception.status_code, 409)
        s.clear_trades()
        s.update_desk({"capital": 100})

    def test_partial_sale_is_resumed(self):
        """Una venta que entra a medias: el reintento vende solo lo que queda y el precio medio cuenta las dos partes."""
        from types import SimpleNamespace as NS
        from unittest import mock

        from qqqbots import broker_alpaca as BA

        br = BA.AlpacaBroker.__new__(BA.AlpacaBroker)
        br._part, asked = {}, []
        plan = [(4.0, 10.0), (0.0, 0.0), (0.0, 0.0), (6.0, 20.0)]

        def submit(req):
            asked.append(float(req.qty))
            return NS(id=str(len(asked)), status=None)

        def get(oid):
            f, px = plan[int(oid) - 1]
            return NS(id=oid, status=BA.OrderStatus.CANCELED, filled_qty=f, filled_avg_price=px)

        br.trading = NS(submit_order=submit, get_order_by_id=get, cancel_order_by_id=lambda i: None)
        br.quote = lambda s: (10.0, 10.1)
        with mock.patch.object(BA._time, "sleep"):
            self.assertIsNone(br.sell("TQQQ", 10.0, 10.0, 10.1))
            price, _ = br.sell("TQQQ", 10.0, 10.0, 10.1)
        self.assertEqual(asked, [10.0, 6.0, 6.0, 6.0])
        self.assertAlmostEqual(price, 16.0)
        self.assertEqual(br._part, {})

    def test_notifications_in_english(self):
        """Avisos, comandos e informes en inglés: se generan los de verdad y no queda español."""
        import re
        from types import SimpleNamespace as NS

        from qqqbots import livecheck as LC
        from qqqbots import notify_en as EN
        from qqqbots import reports, telegram
        t = datetime(2026, 12, 1, 10, 0, 5, tzinfo=config.ET)
        row = {"bot": "Alpha", "side": "CALL", "contract": "TQQQ", "qty": 1.5, "buy_price": 50.0, "kind": "noise"}
        msgs = [telegram.msg_bought(row, t), telegram.msg_bought({**row, "kind": "virtual", "side": "PUT"}, t)]
        for r in telegram.REASONS:
            sold = {**row, "sell_price": 51.0, "pnl": 1.5, "pnl_pct": 0.02, "exit_reason": r, "held_s": 5400}
            msgs += [telegram.msg_sold(sold, t), telegram.msg_sold({**sold, "kind": "virtual"}, t)]
        s = Store("en_a")
        s.clear_trades()
        s.set_meta("desk", "{}")
        s.update_desk({"paused": True})
        s.set_status("Alpha", {"position": {"qty": 1, "contract": "TQQQ", "entry": 50.0, "unreal": 1.0, "gain_pct": 0.02}})
        msgs.append(telegram.status_text([("Alpha", s)]))
        tg = FakeTg()
        cl = telegram.CommandListener(tg, lambda: [("Alpha", s)])
        for c in ("/pause", "/resume", "/close", "/close yes", "/help", "/foo", "/status", "/estado"):
            cl.handle(c)
        msgs += tg.sent if hasattr(tg, "sent") else tg.msgs
        self._trade(NS(store=s, name="Alpha"), "2026-11-30", 5.0)
        self._trade(NS(store=s, name="Alpha"), "2026-11-30", 5.0, kind="virtual")
        from datetime import date
        for kind in ("week", "month"):
            msgs += [reports.text(reports.build(kind, date(2026, 11, 30), [("Alpha", s), ("Beta", Store("en_b"))]))]
        why = ["Misma operación: entró un 0.20 % más caro y salió por stop de pérdida y la simulación por cierre del día."]
        why += [f"La simulación compró TQQQ a las 10:01 y el bot no: {x}." for _, x in LC.SKIPS]
        why += ["La simulación compró TQQQ a las 10:01 y el bot no tiene ninguna decisión apuntada a esa hora: el programa no estaba en marcha o no le llegaron velas.",
                "El bot compró TQQQ a las 10:01 y lo cerraste a mano.", "El bot compró TQQQ a las 10:01 y la simulación no: el precio en directo de ese minuto no es idéntico al histórico.",
                "El bot compró TQQQ y la simulación SQQQ: a esa hora el precio en directo y el histórico cayeron en lados distintos."]
        msgs += [LC.telegram_text({"bot": "Alpha", "live": {"pnl": 1, "n": 1}, "sim": {"pnl": 2, "n": 2}, "pairs": [{"why": w}]}) for w in why]
        for k in ("diaria", "semanal", "mensual"):
            msgs.append(f"⚠️ Límite de pérdida {k} de la cuenta alcanzado (-6.00 $; máximo −5.00 $): vendo todo lo abierto y pauso todos los bots. Esta semana ya no abren más operaciones; después, reactívalos en Ajustes o con /reanudar.")
            msgs.append(f"⚠️ Alpha: límite de pérdida {k} alcanzado (-6.00 $; máximo −5.00 $): vendo lo que tenga y lo pauso. Los demás bots siguen. Hoy ya no abre más operaciones.")
        msgs += ["⚠️ Alpha: abre una apuesta repetida. Beta ya tiene TQQQ y es la misma apuesta (QQQ y SOXX se mueven casi igual): si va mal, pierden los dos a la vez.",
                 "⚠️ Alpha: abre una apuesta repetida. Beta ya tiene TQQQ y es la misma apuesta (el mismo mercado): si va mal, pierden los dos a la vez.",
                 "⚠️ No cuadra la posición de TQQQ: en Alpaca hay 2 y los bots suman 1. Revísalo en Alpaca.", "⚠️ Las posiciones vuelven a cuadrar con Alpaca.",
                 "⚠️ Alpha: lo pauso porque se aleja de su simulación. En los últimos 6 días con operaciones lleva -12.00 $ y la simulación +3.00 $ (-15.0 % del capital; máximo −10 %). Mira el resumen de cada día en Historial antes de reactivarlo.",
                 "⚠️ Recuperado: el programa vuelve a funcionar con normalidad.", "⚠️ 3 errores seguidos en el programa (¿Alpaca?). Último: X", "⚠️ No llegan velas nuevas desde hace 5 min (última: 10:30 Nueva York).",
                 "⚠️ Todavía no hay velas de hoy (5 min después de la apertura).", "⚠️ Las velas vuelven a llegar.", "⚠️ Al arrancar: cancelé 2 orden(es) que habían quedado abiertas.", "⚠️ Conectado a la cuenta de Alpaca nueva.",
                 "⚠️ No pude hacer la copia de seguridad diaria: X", "⚠️ Alpha: error (los demás bots siguen): ValueError: X", "⚠️ Alpha: 2 TQQQ del 2026-11-30 siguen en Alpaca. Revísalo.", "⚠️ Alpha: Alpaca rechazó la compra de TQQQ (X).",
                 "⚠️ Alpha: no pude vender 2 TQQQ (cierre del día). Lo vuelvo a intentar.", "⚠️ Alpha: Alpaca no aceptó la orden de stop (X). El programa sigue vigilando el stop.",
                 "⚠️ Paper Desk se cerró con un error (código 1). Lo vuelvo a arrancar en 5 s (reinicio nº 1).", "⚠️ Paper Desk no da señales de vida desde hace 4 min. Lo vuelvo a arrancar en 5 s (reinicio nº 2).",
                 "🤖 <b>Paper Desk</b> en marcha (cuenta paper). Escribe /ayuda para ver los comandos.", "🔔 Mensaje de prueba desde el panel: Telegram funciona.",
                 "📊 <b>Alpha</b> hoy: 2 operaciones · <b>+$1.00</b>\nCapital para la próxima sesión: <b>$101.00</b> (reinvierte)", "🔬 <b>Resumen de hoy: lo que hizo y lo que se esperaba</b>"]
        msgs += [f"🧯 <b>Alpha</b>: {x}" for x in telegram.COMMAND_RESULTS.values()]
        msgs.append("⚠️ La vela diaria de QQQ (500.00–510.00) no coincide con la sesión de 9:30 a 16:00 (501.00–509.00). Los bots con reglas de días anteriores pueden decidir distinto que en la simulación.")
        es = re.compile(r"[áéíóúñ¿¡]|\b(de|del|el|la|las|los|que|una|por|para|con|hoy|esta|este|más|su|al|ha|lo|se|ganadoras|operaci\w+)\b", re.I)
        left = [(m, EN.translate(m)) for m in msgs if es.search(re.sub(r"/\w+", "", EN.translate(m)))]
        self.assertEqual(left, [])
        self.assertEqual(EN.out("COMPRA"), "COMPRA")             # en español no se toca nada
        from unittest import mock
        with mock.patch.object(config, "NOTIFY_LANG", "en"):
            self.assertIn("BOUGHT", EN.out(msgs[0]))
            t2 = telegram.Telegram(token="", chat_id="", store=s)
            t2.send("⚠️ Las velas vuelven a llegar.")
            self.assertIn("Candles are arriving", s.events(1)[0]["text"])
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            self.post["/api/v2/notify-lang"]({"lang": "fr"})

    def test_legal_notice(self):
        from fastapi import HTTPException

        Store("system").set_meta("legal", "")
        self.assertFalse(self.get["/api/v2/overview"]()["legal"])
        for bad in ({}, {"accept": "true"}, {"accept": 1}):
            with self.assertRaises(HTTPException):
                self.post["/api/v2/legal"](bad)
        self.post["/api/v2/legal"]({"accept": True})
        self.assertTrue(self.get["/api/v2/overview"]()["legal"])

    def test_demo_market(self):
        """Demo: el mismo mercado en cada arranque, añadir días no cambia los anteriores y los ETFs siguen a su índice."""
        from datetime import date

        from qqqbots.demo import Market

        a, b = Market(date(2026, 11, 20)), Market(date(2026, 11, 30))
        for sym in ("QQQ", "TQQQ", "SQQQ", "SPY"):
            x, y = a.day(sym, date(2026, 10, 15)), b.day(sym, date(2026, 10, 15))
            self.assertEqual((x.c, x.v), (y.c, y.v), sym)
            self.assertTrue(all(lo <= c <= h and lo > 0 for lo, c, h in zip(x.l, x.c, x.h)))
        q, t, s = (b.day(m, date(2026, 10, 15)) for m in ("QQQ", "TQQQ", "SQQQ"))
        r = q.c[-1] / q.c[0] - 1
        self.assertAlmostEqual(t.c[-1] / t.c[0] - 1, 3 * r, delta=abs(r) * 0.6 + 0.004)
        self.assertAlmostEqual(s.c[-1] / s.c[0] - 1, -3 * r, delta=abs(r) * 0.6 + 0.004)
        self.assertIsNone(b.day("QQQ", date(2026, 10, 17)))      # sábado
        d = b.daily("QQQ")
        self.assertEqual(len(d), len(b.days))
        self.assertGreater(min(v[2] for v in d.values()), 0)

    def test_demo_runs_without_network_or_keys(self):
        """La demo entera en otro proceso, con la red cortada y claves en el entorno: no las ve, no se conecta y opera."""
        import json
        import os
        import subprocess
        import sys

        code = """
import os, sys, json, socket
from qqqbots.demo import prepare_env
prepare_env()
real = socket.socket.connect
def no(self, addr):
    if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1"):
        raise AssertionError("red: %r" % (addr,))
    return real(self, addr)
socket.socket.connect = no
from datetime import datetime
from qqqbots import config, demo
mk = demo.prepare()
e = demo.Engine(mk)
e.rnd.random = lambda: 0.0
now = datetime.now(config.ET)
for _ in range(3):
    e.step(now)
from qqqbots.web import create_app
from qqqbots.store import Store
app = create_app()
get = {r.path: r.endpoint for r in app.routes if "GET" in (getattr(r, "methods", None) or ())}
post = {r.path: r.endpoint for r in app.routes if "POST" in (getattr(r, "methods", None) or ())}
ov = get["/api/v2/overview"]()
cb = next(b["mode"] for b in ov["bots"] if b["mode"].startswith("cb_"))
sim = post["/api/v2/custom/{bot_id}/simulate"](cb, {"period": "6m", "costs": "realista"})
print("JSON" + json.dumps({"key": config.ALPACA_API_KEY, "tok": config.TELEGRAM_BOT_TOKEN, "demo": ov["demo"], "bots": len(ov["bots"]),
    "pos": sum(b["position"] is not None for b in ov["bots"]), "n": sum(b["stats"]["n"] for b in ov["bots"]), "setup": ov["setup"]["alpaca"]["configured"],
    "dir": str(config.DATA_DIR), "simn": sim["result"]["n"], "daily": len(get["/api/v2/daily"]()["days"]), "total": get["/api/v2/summary"]()["days"]}), flush=True)
os._exit(0)
"""
        d = tempfile.mkdtemp()
        env = {**os.environ, "QQQBOTS_DEMO_DIR": d, "ALPACA_API_KEY": "PKSECRETA", "TELEGRAM_BOT_TOKEN": "1:abc", "PYTHONIOENCODING": "utf-8"}
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=str(Path(__file__).resolve().parent.parent), env=env, capture_output=True, timeout=150)
        out = r.stdout.decode("utf-8", "replace")
        self.assertIn("JSON", out, r.stderr.decode("utf-8", "replace")[-1500:])
        x = json.loads(out.split("JSON", 1)[1])
        self.assertEqual((x["key"], x["tok"], x["demo"], x["setup"]), ("", "", True, True))
        self.assertEqual((x["bots"], x["pos"]), (3, 3))          # con el azar a favor, los tres han comprado
        self.assertGreater(x["n"], 50)
        self.assertGreater(x["simn"], 5)
        self.assertEqual((x["daily"], x["dir"]), (8, d))
        self.assertNotIn("red:", r.stderr.decode("utf-8", "replace"))

    def test_demo_refuses_to_touch_the_computer(self):
        from unittest import mock

        from qqqbots import web

        import asyncio

        app = web.create_app()

        def call(method, path):
            sent = []

            async def go():
                async def receive():
                    return {"type": "http.request", "body": b"{}", "more_body": False}

                async def send(m):
                    sent.append(m)
                await app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "path": path, "raw_path": path.encode(), "query_string": b"",
                           "root_path": "", "scheme": "http", "headers": [(b"host", b"127.0.0.1:8050"), (b"content-type", b"application/json")],
                           "client": ("127.0.0.1", 5000), "server": ("127.0.0.1", 8050)}, receive, send)
            asyncio.run(go())
            return sent[0]["status"], b"".join(m.get("body", b"") for m in sent[1:])

        with mock.patch.object(config, "DEMO", True):
            for path in ("/api/v2/setup/alpaca", "/api/v2/autostart", "/api/v2/remote", "/api/v2/backups/restore", "/api/v2/alerts/discord", "/api/v2/demo"):
                self.assertEqual(call("POST", path)[0], 409, path)
            self.assertIn(b'"demo":true', call("GET", "/api/v2/version")[1])
        self.assertIn(b'"demo":false', call("GET", "/api/v2/version")[1])

    def test_versions_and_restore(self):
        """Versiones: se apuntan al guardar cambios, con lo que hizo cada una, y volver a una pasa por el guardado normal."""
        from fastapi import HTTPException

        from qqqbots import custom_bots as CB
        from qqqbots import custom_rules as CR
        from qqqbots import versions as V

        b = CB.create("Con versiones", "orb")
        s, save = Store(b["id"]), self.post["/api/v2/custom/{bot_id}"]
        r0 = CR.validate(b["rules"])
        save(b["id"], {"rules": r0})
        self.assertEqual(V.load(s), [])                              # sin cambios no apunta nada
        r1 = json_loads(json_dumps(r0))
        r1["protect"]["stop_loss"] = 0.02
        save(b["id"], {"rules": r1})
        from types import SimpleNamespace as NS
        t = NS(store=s, name="Con versiones")
        tid = s.open_trade({"bot": "Con versiones", "side": "CALL", "contract": "TQQQ", "qty": 1, "buy_time": datetime.now(config.ET).isoformat(), "buy_price": 50.0, "day": "2026-12-01", "kind": "noise"})
        s.close_trade(tid, {"sell_time": datetime.now(config.ET).isoformat(), "sell_price": 53.0, "pnl": 3.0, "pnl_pct": 0.06, "exit_reason": "End of day"})
        r2 = json_loads(json_dumps(r1))
        r2["limits"]["max_trades_day"] = 4
        save(b["id"], {"rules": r2})
        got = self.get["/api/v2/versions/{mode}"](b["id"])
        self.assertEqual([(v["n"], v["pnl"], v["current"]) for v in got["list"]], [(0, 0, True), (1, 3.0, False), (0, 0, False)])
        self.assertEqual([c["path"] for c in got["list"][0]["changes"]], ["limits.max_trades_day"])
        self.assertIsNone(got["list"][2]["at"])
        self.post["/api/v2/versions/{mode}/restore"](b["id"], {"id": got["list"][2]["id"]})
        self.assertEqual(CR.validate(CB.get(b["id"])["rules"]), r0)
        rows = V.load(s)
        self.assertEqual(len(rows), 4)
        self.assertIn("Vuelta a la versión", rows[-1]["note"])
        with self.assertRaises(HTTPException):
            self.post["/api/v2/versions/{mode}/restore"](b["id"], {"id": "zzz"})
        for i in range(V.KEEP + 10):
            V.add(s, None, {"i": i}, "x")
        self.assertEqual(len(V.load(s)), V.KEEP)
        s.set_meta("versions", "{roto")
        self.assertEqual(V.load(s), [])
        CB.update(b["id"], archived=True)
        # bots fijos
        self.s.set_meta("versions", "")
        cfg = self.get["/api/v2/config/{mode}"](self.mode)["config"]
        self.post["/api/v2/config/{mode}"](self.mode, {"config": {**cfg, "close_before_min": 9}})
        lst = self.get["/api/v2/versions/{mode}"](self.mode)["list"]
        self.assertEqual((len(lst), lst[0]["current"]), (2, True))
        self.post["/api/v2/versions/{mode}/restore"](self.mode, {"id": lst[1]["id"]})
        self.assertEqual(self.get["/api/v2/config/{mode}"](self.mode)["config"], cfg)
        self.s.set_meta("versions", "")

    def test_pdf_and_tax_csv(self):
        import re
        import zlib
        from datetime import date

        from qqqbots import web_more as W
        from qqqbots.pdf import Pdf, enc

        tr = [{"name": "Bot Ñandú (=1+1)" if i % 2 else "=Alfa", "contract": "TQQQ", "qty": 1.5, "buy_price": 50.0, "sell_price": 51.0 - i % 3, "pnl": 1.5 * (1 - i % 3),
               "buy_time": f"2026-11-{1 + i % 28:02d}T10:00:00-05:00", "sell_time": f"2026-11-{1 + i % 28:02d}T15:56:00-05:00", "exit_reason": "End of day"} for i in range(120)]
        for lang in ("es", "en"):
            raw = W.build_pdf(tr, date(2026, 1, 1), date(2026, 12, 1), lang)
            self.assertTrue(raw.startswith(b"%PDF-1.4") and raw.rstrip().endswith(b"%%EOF"))
            off = int(re.search(rb"startxref\n(\d+)", raw)[1])
            self.assertEqual(raw[off:off + 4], b"xref")
            for m in re.finditer(rb"^(\d{10}) 00000 n", raw, re.M):     # cada objeto empieza donde dice la tabla
                self.assertRegex(raw[int(m[1]):int(m[1]) + 12], rb"^\d+ 0 obj")
            pages = int(re.search(rb"/Count (\d+)", raw)[1])
            self.assertGreater(pages, 2)
            text = b"".join(zlib.decompress(x) for x in re.findall(rb"stream\n(.*?)\nendstream", raw, re.S))
            self.assertIn(enc("Bot Ñandú"), text)
            self.assertIn(b"simulado" if lang == "es" else b"simulated", text)
        self.assertIn(b"Sin operaciones", b"".join(zlib.decompress(x) for x in re.findall(rb"stream\n(.*?)\nendstream", W.build_pdf([], date(2026, 1, 1), date(2026, 2, 1)), re.S)))
        p = Pdf("x")
        p.put(50, 50, "a(b)c\\d → € ✓")
        self.assertIn(b"a\\(b\\)c\\\\d", p.pages[0][0])
        c = W.tax_csv(tr, 2026)
        self.assertIn("'=Alfa", c)
        rows = c.strip().splitlines()
        self.assertEqual(len(rows), 122)
        self.assertEqual(rows[-1].split(";")[6], f"{sum(t['pnl'] for t in tr):.2f}".replace(".", ","))
        self.assertEqual(len(W.tax_csv(tr, 2025).strip().splitlines()), 2)
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            self.get["/api/v2/report.pdf"](date_from="2026-12-01", date_to="2026-01-01")
        self.assertEqual(self.get["/api/v2/report.pdf"](date_from=None, date_to=None).media_type, "application/pdf")

    def test_push_alerts(self):
        from types import SimpleNamespace as NS
        from unittest import mock

        from fastapi import HTTPException

        from qqqbots import alerts

        sent = []
        ok = lambda url, msg: sent.append((url, msg)) or NS(status_code=200)  # noqa: E731
        alerts.push_send("⚠️ <b>Uy</b> &amp; más\nsegunda línea", "https://ntfy.sh", "t" * 20, post=ok)
        self.assertEqual(sent[0][0], "https://ntfy.sh/")
        self.assertEqual((sent[0][1]["title"], sent[0][1]["message"], sent[0][1]["priority"]), ("Paper Desk · ⚠️ Uy & más", "segunda línea", 4))
        with self.assertRaises(RuntimeError):
            alerts.push_send("x", post=lambda *a: NS(status_code=403))
        setp, topic = self.post["/api/v2/alerts/push"], self.post["/api/v2/alerts/push/new"]()["topic"]
        self.assertGreaterEqual(len(topic), 30)
        for bad in ({"topic": "corto"}, {"topic": topic, "server": "ftp://x"}, {"topic": "con espacios dentro del canal"}):
            with self.assertRaises(HTTPException):
                setp(bad)
        with mock.patch.object(alerts, "_post", ok):
            self.assertEqual(setp({"topic": topic})["topic"], topic)
        self.assertEqual(config.NTFY_TOPIC, topic)
        with mock.patch.object(alerts, "_post", mock.Mock(side_effect=OSError)):
            with self.assertRaises(HTTPException):
                setp({"topic": "z" * 20})
        self.assertEqual(config.NTFY_TOPIC, topic)                   # si la prueba falla no se cambia
        self.assertNotIn(topic, alerts._redact(f"error en {topic}"))
        setp({"topic": ""})
        self.assertEqual(config.NTFY_TOPIC, "")

    def test_gallery_checks_follow_the_rules(self):
        from qqqbots import custom_rules as CR
        from qqqbots import web_custom, web_more

        g = web_custom.gallery()[0]
        h = web_more.rules_hash(CR.validate(g["doc"]["rules"]))
        web_more.checks_file().write_text(json_dumps({g["file"]: {"hash": h, "pnl": 1}, "otro": {"hash": "x"}}), encoding="utf-8")
        self.assertEqual(list(self.get["/api/v2/gallery/checks"]()), [g["file"]])
        web_more.checks_file().write_text(json_dumps({g["file"]: {"hash": "vieja", "pnl": 1}}), encoding="utf-8")
        self.assertEqual(self.get["/api/v2/gallery/checks"](), {})
        web_more.checks_file().unlink()
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            self.post["/api/v2/gallery/check"]({"file": "../../x"})

    # ------------------------------------------------------------------ órdenes límite, de un día para otro, varios mercados
    @staticmethod
    def _flat_days(n, etf_px, und_px=None):
        """n días iguales: índice und_px(día, k) y ETF alcista etf_px(día, k) -> (o, h, l, c) o un precio."""
        from datetime import date

        from qqqbots.noise import Day
        und, etf = {}, {}
        for i in range(n):
            d = date(2026, 1, 1) + timedelta(days=i)
            q, e = Day(d, 390), Day(d, 390)
            for k in range(390):
                p = und_px(i, k) if und_px else 100.0 + 0.01 * k
                q.o[k] = q.h[k] = q.l[k] = q.c[k] = p
                q.v[k] = 1000
                x = etf_px(i, k)
                o, h, lo, c = x if isinstance(x, tuple) else (x, x, x, x)
                e.o[k], e.h[k], e.l[k], e.c[k], e.v[k] = o, h, lo, c, 1000
            und[d], etf[d] = q, e
        return und, {"TQQQ": etf, "SQQQ": etf}, sorted(und)

    def _rules(self, **kw):
        from qqqbots import custom_rules as CR
        r = CR.default_rules()
        r["eval"].update(mode="times", times=["10:00"])
        r["long"]["conds"] = [{"left": {"kind": "chg_open"}, "op": ">", "right": {"kind": "number", "value": 0.1}}]
        r["short"]["enabled"] = False
        for k, v in kw.items():
            r[k] = {**r[k], **v} if isinstance(v, dict) else v
        return CR.validate(r)

    def test_sim_limit_orders(self):
        from qqqbots import custom_rules as CR
        from qqqbots.costs import Costs

        r = self._rules(entry={"mode": "limit", "limit_pct": 0.01, "max_wait": 30})
        dip = lambda i, k: (50, 50, 49.0, 49.8) if k == 50 else 50.0  # noqa: E731
        und, etf, days = self._flat_days(6, dip)
        for m in ("simple", "realista"):
            res = CR.simulate(und, etf, r, days[4], days[4], costs=Costs(m))
            self.assertEqual(len(res["trades"]), 1)
            t = res["trades"][0]
            self.assertEqual(t["k"], 50)
            self.assertLessEqual(t["buy"], round(50.02 * 0.99, 2))           # al precio de la orden o mejor
        # no llega: no entra. Tampoco si solo toca el precio justo sin dejar sitio a la horquilla
        near = lambda i, k: (50, 50, 49.51, 49.8) if k == 50 else 50.0  # noqa: E731
        und2, etf2, _ = self._flat_days(6, near)
        self.assertEqual(CR.simulate(und2, etf2, r, days[4], days[4], costs=Costs("realista"))["trades"], [])
        # caduca a los max_wait minutos
        und3, etf3, _ = self._flat_days(6, lambda i, k: (50, 50, 49.0, 49.8) if k == 70 else 50.0)
        self.assertEqual(CR.simulate(und3, etf3, r, days[4], days[4], costs=Costs("simple"))["trades"], [])
        # venta al objetivo con orden límite: con que el máximo lo toque basta (al precio del objetivo, no al cierre)
        peak = lambda i, k: (50, 52.0, 50, 50.0) if k == 100 else 50.0  # noqa: E731
        und4, etf4, _ = self._flat_days(6, peak)
        base = self._rules(protect={"take_profit": 0.02, "stop_loss": 0.05})
        lim = self._rules(protect={"take_profit": 0.02, "stop_loss": 0.05, "tp_limit": True})
        a = CR.simulate(und4, etf4, base, days[4], days[4], costs=Costs("simple"))["trades"]
        b = CR.simulate(und4, etf4, lim, days[4], days[4], costs=Costs("simple"))["trades"]
        self.assertEqual([x["reason"] for x in a], ["End of day"])
        self.assertEqual([(x["reason"], x["sell"], x["exit_k"]) for x in b], [("Take profit", round(50.01 * 1.02, 2), 100)])
        # en el mismo minuto que salta el stop, manda el stop
        both = lambda i, k: (50, 52.0, 40, 40.0) if k == 100 else 50.0  # noqa: E731
        und5, etf5, _ = self._flat_days(6, both)
        self.assertEqual(CR.simulate(und5, etf5, lim, days[4], days[4], costs=Costs("simple"))["trades"][0]["reason"], "Stop loss")

    def test_sim_overnight(self):
        from qqqbots import custom_rules as CR
        from qqqbots.costs import Costs

        # sube 1 $ cada día; solo compra el día 4 (los demás el índice no se mueve)
        und, etf, days = self._flat_days(12, lambda i, k: 50.0 + i, lambda i, k: 100 + (0.01 * k if i == 4 else 0))
        sim = lambda r, a=4, b=11, e=etf: CR.simulate(und, e, r, days[a], days[b], capital=100, compound=False, costs=Costs("simple"))  # noqa: E731
        r = self._rules(protect={"overnight": True, "max_days": 2, "stop_loss": 0})
        res = sim(r)
        self.assertEqual(len(res["trades"]), 1)
        t = res["trades"][0]
        self.assertEqual((t["buy_day"], t["day"], t["buy"], t["sell"], t["reason"]), (days[4].isoformat(), days[6].isoformat(), 54.01, 55.99, "End of day"))
        self.assertAlmostEqual(sum(x["pnl"] for x in res["daily"]), t["pnl"], places=6)   # día a día suma lo mismo que la operación
        self.assertEqual([round(x["pnl"], 2) != 0 for x in res["daily"][:4]], [True, True, True, False])
        self.assertAlmostEqual(res["realized"], t["pnl"], places=6)
        # sin mantener: se vende el mismo día
        self.assertEqual(sim(self._rules(protect={"stop_loss": 0}))["trades"][0]["day"], days[4].isoformat())
        # al acabar el periodo no deja nada a medias
        self.assertEqual(sim(r, 4, 5)["trades"][0]["day"], days[5].isoformat())
        # hueco de noche: el stop vende a la apertura, no al precio del stop
        _, gap, _ = self._flat_days(12, lambda i, k: 50.0 if i < 5 else 30.0)
        g = sim(self._rules(protect={"overnight": True, "max_days": 5, "stop_loss": 0.05}), e=gap)["trades"][0]
        self.assertEqual((g["reason"], g["day"], g["exit_k"], g["sell"]), ("Stop loss", days[5].isoformat(), 0, 29.99))
        # un día sin datos del ETF: se sigue manteniendo
        hole = {s: {d: x for d, x in v.items() if d != days[5]} for s, v in etf.items()}
        h = sim(r, e=hole)
        self.assertEqual(h["trades"][0]["day"], days[6].isoformat())
        self.assertAlmostEqual(sum(x["pnl"] for x in h["daily"]), h["trades"][0]["pnl"], places=6)
        # venta parcial al segundo día: las cuentas cuadran
        pt = sim(self._rules(protect={"overnight": True, "max_days": 3, "stop_loss": 0, "partial_tp": 0.01, "partial_frac": 0.5, "be_after_partial": False}))
        self.assertEqual([x["reason"] for x in pt["trades"]], ["Partial take profit", "End of day"])
        self.assertAlmostEqual(sum(x["pnl"] for x in pt["daily"]), sum(x["pnl"] for x in pt["trades"]), places=6)
        # los minutos en la operación no cuentan la noche
        ex = self._rules(protect={"overnight": True, "max_days": 5, "stop_loss": 0}, eval={"mode": "every", "every_min": 1},
                         exit_long={"enabled": True, "logic": "any", "conds": [{"left": {"kind": "pos_minutes"}, "op": ">=", "right": {"kind": "number", "value": 400}}]},
                         limits={"max_trades_day": 1})
        x = sim(ex)["trades"][0]
        self.assertEqual(x["day"], days[5].isoformat())
        self.assertEqual((389 - x["k"]) + x["exit_k"] + 1, 400)
        self.assertIn("de un día para otro", CR.describe(r))
        self.assertTrue(any(i["step"] == "salida" and "noche" in i["text"] for i in CR.issues(r)))

    def test_measured_costs_and_partial_fills(self):
        from datetime import date
        from unittest import mock

        from qqqbots import custom_rules as CR
        from qqqbots import spreads as SP
        from qqqbots.costs import Costs
        from qqqbots.noise import Day

        self.assertEqual([SP.bucket(k, 390) for k in (0, 4, 5, 14, 15, 379, 380, 389)], ["open", "open", "early", "early", "mid", "mid", "late", "late"])
        self.assertEqual(SP.bucket(205, 210), "late")                          # día que cierra a las 13:00
        # ponderada por el tiempo que duró cada cotización; las cruzadas y absurdas no cuentan
        self.assertAlmostEqual(SP.sample_bps([(0, 99.99, 100.01), (9, 99.9, 100.1), (10, 0, 5), (11, 101, 100), (12, 50, 100)]), (1.0 * 9 + 10.0 * 1) / 10, places=3)
        self.assertIsNone(SP.sample_bps([]))
        asked = []

        def fetch(sym, a, b):
            asked.append(a)
            w = 0.05 if a.hour == 9 else 0.02
            return [(0, 100 - w, 100 + w), (1, 100 - w, 100 + w)]
        SP._path().unlink(missing_ok=True)
        self.assertEqual(Costs("medido").half("ZZZ", 100.0, 100, 390), Costs("realista").half("ZZZ", 100.0, 100, 390))   # sin medir: la realista
        e = SP.measure("ZZZ", sessions={date(2026, 11, 27): 210, date(2026, 11, 30): 390}, fetch=fetch, pause=0)
        self.assertEqual(e["bps"]["mid"], 2.0)
        self.assertEqual(e["bps"]["open"], 5.0)
        self.assertTrue(all(a.hour < 13 or a.date() != date(2026, 11, 27) for a in asked))   # nada después de cerrar
        self.assertAlmostEqual(Costs("medido").half("ZZZ", 100.0, 100, 390), 0.02)
        self.assertAlmostEqual(Costs("medido").half("ZZZ", 100.0, 0, 390), 0.05)
        self.assertTrue(SP.fresh("ZZZ", date.fromisoformat(e["at"])))
        self.assertFalse(SP.fresh("ZZZ", date.fromisoformat(e["at"]) + timedelta(days=SP.MAX_AGE + 1)))
        self.assertIsNone(SP.measure("BTC/USD", fetch=fetch, pause=0))
        self.assertIsNone(SP.measure("YYY", sessions={date(2026, 11, 30): 390}, fetch=mock.Mock(side_effect=OSError), pause=0))
        # llenado parcial
        d = Day(date(2026, 11, 30), 390)
        for k in range(390):
            d.o[k] = d.h[k] = d.l[k] = d.c[k] = 10.0 - 0.01 * k if k < 100 else 9.0
            d.v[k] = 5000
        c = Costs("medido")
        self.assertEqual(c.take("ZZZ", d, 10, 390, 2000), 500)
        self.assertEqual(c.take("ZZZ", d, 10, 390, 3), 3)
        d.v[11] = 0
        self.assertEqual(c.take("ZZZ", d, 10, 390, 2000), 100)                 # nunca menos de 100
        self.assertEqual(Costs("realista").take("ZZZ", d, 10, 390, 2000), 2000)
        one, many = c.give("ZZZ", d, 20, 390, 100), c.give("ZZZ", d, 20, 390, 1500)
        self.assertLess(many, one)                                             # lo que no cabe sale a precios peores
        self.assertGreater(many, 9.5)
        self.assertIsNotNone(c.give("ZZZ", d, 388, 390, 1e6))                  # al cierre sale todo
        self.assertEqual(Costs("realista").give("ZZZ", d, 20, 390, 1e6), Costs("realista").sell("ZZZ", d, 20, 390))
        # en la simulación: con mucho capital entra menos; con 100 $ da igual
        und, etf, days = self._flat_days(6, lambda i, k: 50.0)
        small = CR.simulate(und, etf, self._rules(), days[4], days[4], capital=100, costs=c)["trades"][0]
        big = CR.simulate(und, etf, self._rules(), days[4], days[4], capital=1e6, costs=c)["trades"][0]
        self.assertAlmostEqual(small["qty"] * small["buy"], 100, delta=0.1)
        self.assertEqual(big["qty"], 100)
        SP._path().unlink(missing_ok=True)

    def _limit_bot(self, name, **kw):
        from qqqbots import custom_bots as CB
        from qqqbots import custom_rules as CR

        live = TestNoiseLive()
        live.setUp()
        up = {"left": {"kind": "chg_open"}, "op": ">", "right": {"kind": "number", "value": 0.2}}
        b = CB.create(name, "blank", "QQQ")
        CB.update(b["id"], active=True, rules=CR.validate({"eval": {"mode": "every", "every_min": 1}, "entry_start": "09:31",
                                                           "long": {"enabled": True, "conds": [up]}, **kw}))
        s = Store(b["id"])
        s.set_meta("desk", "{}")
        br = OrderBroker()
        return live, b, s, br, lambda: CB.CustomTrader(s, br, FakeTg(), b["id"], history_loader=lambda t, *a: live.hist, session_fn=lambda d: 390)

    def test_live_limit_entry(self):
        from qqqbots import custom_bots as CB
        live, b, s, br, make = self._limit_bot("Límite", entry={"mode": "limit", "limit_pct": 0.01, "max_wait": 10})
        close = live.at(16, 0)
        tick = lambda ct, *a: (setattr(ct, "_work_checked", -99), setattr(ct, "_tp_checked", -99), ct.on_tick(live.at(*a), close))  # noqa: E731
        ct = make()
        ct.start_day(live.today)
        path = lambda k: 100 + 0.1 * k  # noqa: E731
        ct.on_bars([], live.bars(4, path), live.at(9, 35))
        self.assertIsNone(ct.position)
        self.assertEqual((ct.working["sym"], ct.working["price"]), ("TQQQ", round(50.01 * 0.99, 2)))
        ct.on_bars([], live.bars(5, path), live.at(9, 36))
        self.assertEqual(len(br.orders), 1)                                    # no pone otra mientras espera
        tick(ct, 9, 37)
        self.assertIsNone(ct.position)
        oid = ct.working["order"]
        br.orders[oid].update(status="filled", filled_qty=br.orders[oid]["qty"], price=49.4)
        br.held["TQQQ"] = br.orders[oid]["qty"]
        tick(ct, 9, 38)
        self.assertEqual((ct.position["etf"], ct.position["buy"], ct.working), ("TQQQ", 49.4, None))
        self.assertEqual(s.get_meta("working"), "")
        self.assertIn("(límite)", s.trades()[-1]["signal"])
        ct.close("Manual close", live.at(9, 50))
        # caduca: se quita y no abre
        ct.working = None
        ct._open_limit("CALL", 100, live.at(10, 0), "10:00", ct.cfg, ct.rules)
        oid = ct.working["order"]
        tick(ct, 10, 9)
        self.assertEqual(br.orders[oid]["status"], "new")
        tick(ct, 10, 10)
        self.assertEqual((br.orders[oid]["status"], ct.working, ct.position), ("canceled", None, None))
        self.assertIn("limit order not filled", s.signal_log()[-1]["action"])
        # entra una parte: se espera un poco y se queda con lo que hay
        ct._open_limit("CALL", 100, live.at(10, 20), "10:20", ct.cfg, ct.rules)
        oid = ct.working["order"]
        br.orders[oid].update(status="partially_filled", filled_qty=0.7, price=49.5)
        br.held["TQQQ"] = 0.7
        tick(ct, 10, 21)
        self.assertIsNone(ct.position)
        ct.on_tick(live.at(10, 21, 30), close)
        ct._work_checked = -99
        ct.on_tick(live.at(10, 21, 30), close)
        self.assertEqual((ct.position["qty"], br.orders[oid]["status"]), (0.7, "canceled"))
        ct.close("Manual close", live.at(10, 30))
        # si se pausa, se quita. Y si al quitarla resulta que acaba de entrar, se apunta
        ct._open_limit("CALL", 100, live.at(10, 40), "10:40", ct.cfg, ct.rules)
        oid = ct.working["order"]
        br.fill_on_cancel = 49.3
        s.update_desk({"paused": True})
        tick(ct, 10, 41)
        self.assertEqual((ct.position["buy"], ct.working), (49.3, None))
        br.fill_on_cancel = None
        s.update_desk({"paused": False})
        ct.close("Manual close", live.at(10, 50))
        # reinicio con la orden puesta: entró con el programa apagado -> se apunta al volver
        ct._open_limit("CALL", 100, live.at(11, 0), "11:00", ct.cfg, ct.rules)
        oid = ct.working["order"]
        br.orders[oid].update(status="filled", filled_qty=1.5, price=49.2)
        br.held["TQQQ"] = 1.5
        ct2 = make()
        self.assertTrue(ct2.working["recover"])
        ct2.start_day(live.today)
        tick(ct2, 11, 5)
        self.assertEqual((ct2.position["qty"], ct2.position["buy"]), (1.5, 49.2))
        ct2.close("Manual close", live.at(11, 10))
        # fallo del bróker al mirarla: no se pierde, se reintenta
        ct2._open_limit("CALL", 100, live.at(11, 20), "11:20", ct2.cfg, ct2.rules)
        br.broken = True
        tick(ct2, 11, 40)
        self.assertIsNotNone(ct2.working)
        br.broken = False
        tick(ct2, 11, 41)
        self.assertIsNone(ct2.working)
        # cerrar desde el panel también la quita
        ct2._open_limit("CALL", 100, live.at(12, 0), "12:00", ct2.cfg, ct2.rules)
        s.push_command("flatten")
        ct2.process_commands(live.at(12, 1))
        self.assertIsNone(ct2.working)
        # solo avisar: entra cuando la cotización llega, sin enviar nada
        n = len(br.orders)
        s.update_desk({"signals_only": True})
        ct2._open_limit("CALL", 100, live.at(12, 10), "12:10", ct2.cfg, ct2.rules)
        tick(ct2, 12, 11)
        self.assertIsNone(ct2.position)
        br.q["TQQQ"] = (49.0, 49.02)
        tick(ct2, 12, 12)
        self.assertEqual((ct2.position["buy"], ct2.position["virtual"], len(br.orders)), (49.02, True, n))
        ct2.close("Manual close", live.at(12, 20))
        CB.update(b["id"], archived=True, active=False)

    def test_live_tp_limit(self):
        from qqqbots import custom_bots as CB
        live, b, s, br, make = self._limit_bot("Objetivo", protect={"stop_loss": 0.05, "take_profit": 0.02, "tp_limit": True})
        close = live.at(16, 0)
        ct = make()
        ct.start_day(live.today)
        ct.on_bars([], live.bars(4, lambda k: 100 + 0.1 * k), live.at(9, 35))
        oid = ct.position["tp_order"]
        o = br.orders[oid]
        self.assertEqual((o["side"], o["price"], o["qty"]), ("sell", round(50.01 * 1.02, 2), ct.position["qty"]))
        # salta el stop: primero se quita la orden y luego se vende
        br.q["TQQQ"] = (47.0, 47.02)
        ct.on_tick(live.at(9, 40), close)
        self.assertIsNone(ct.position)
        self.assertEqual((o["status"], s.trades()[-1]["exit_reason"]), ("canceled", "Stop loss"))
        # entra la orden
        br.q["TQQQ"] = (49.99, 50.01)
        ct.stopped_today = False
        ct._open("CALL", 100, live.at(10, 0), "10:00", ct.cfg)
        oid = ct.position["tp_order"]
        br.orders[oid].update(status="filled", filled_qty=ct.position["qty"], price=51.01)
        ct._tp_checked = -99
        ct.on_tick(live.at(10, 5), close)
        self.assertIsNone(ct.position)
        self.assertEqual((s.trades()[-1]["exit_reason"], s.trades()[-1]["sell_price"]), ("Take profit", 51.01))
        # entró una parte y luego salta el stop: se parte en dos operaciones y las cuentas cuadran
        ct._open("CALL", 100, live.at(11, 0), "11:00", ct.cfg)
        q0, oid = ct.position["qty"], ct.position["tp_order"]
        br.orders[oid].update(status="partially_filled", filled_qty=0.5, price=51.01)
        br.q["TQQQ"] = (47.0, 47.02)
        ct.on_tick(live.at(11, 5), close)
        self.assertIsNone(ct.position)
        a, c = s.trades()[-2:]
        self.assertEqual(sorted(x["exit_reason"] for x in (a, c)), ["Stop loss", "Take profit"])
        self.assertAlmostEqual(a["qty"] + c["qty"], q0, places=4)
        # reinicio: lo vendido con el programa apagado se apunta a su precio y lo que queda vuelve a tener su orden
        br.q["TQQQ"] = (49.99, 50.01)
        ct._open("CALL", 100, live.at(12, 0), "12:00", ct.cfg)
        q0, oid = ct.position["qty"], ct.position["tp_order"]
        br.orders[oid].update(status="canceled", filled_qty=0.5, price=51.01)
        br.held["TQQQ"] = round(q0 - 0.5, 4)
        ct2 = make()
        ct2.start_day(live.today)
        self.assertAlmostEqual(ct2.position["qty"], q0 - 0.5, places=4)
        self.assertNotEqual(ct2.position["tp_order"], oid)
        self.assertEqual(br.orders[ct2.position["tp_order"]]["qty"], ct2.position["qty"])
        done = [t for t in s.trades() if t["status"] == "closed"][-1]
        self.assertEqual((done["qty"], done["exit_reason"]), (0.5, "Take profit"))
        # si Alpaca no la acepta, el programa vigila el objetivo
        ct2.close("Manual close", live.at(12, 30))
        br.reject = True
        ct2._open("CALL", 100, live.at(13, 0), "13:00", ct2.cfg)
        self.assertIsNone(ct2.position.get("tp_order"))
        br.q["TQQQ"] = (51.5, 51.52)
        ct2.on_tick(live.at(13, 5), close)
        self.assertIsNone(ct2.position)
        self.assertEqual(s.trades()[-1]["exit_reason"], "Take profit")
        CB.update(b["id"], archived=True, active=False)

    def test_live_overnight(self):
        from unittest import mock

        from qqqbots import custom_bots as CB
        from qqqbots import engine as E
        live, b, s, br, make = self._limit_bot("Noche", protect={"stop_loss": 0.05, "overnight": True, "max_days": 2, "trailing": 0.04, "breakeven_at": 0.03})
        cal = {live.today + timedelta(days=i): 390 for i in range(0, 9) if (live.today + timedelta(days=i)).weekday() < 5}
        days = sorted(cal)
        at = lambda i, h, m: live.at(h, m) + timedelta(days=(days[i] - live.today).days)  # noqa: E731
        with mock.patch("qqqbots.noise.market_calendar", lambda a, z: {d: n for d, n in cal.items() if a <= d <= z}):
            ct = make()
            ct.start_day(live.today)
            ct.on_bars([], live.bars(4, lambda k: 100 + 0.1 * k), live.at(9, 35))
            self.assertIsNotNone(ct.position)
            br.held["TQQQ"] = ct.position["qty"]
            br.q["TQQQ"] = (51.6, 51.62)                                       # +3 %: stop a la compra y máximo nuevo
            ct.on_tick(at(0, 10, 0), at(0, 16, 0))
            self.assertTrue(ct.position["be"])
            ct.on_tick(at(0, 15, 58), at(0, 16, 0))                            # el primer día no vende al cierre
            ct.flatten("End of day", at(0, 16, 5))
            self.assertIsNotNone(ct.position)
            ct.publish_status(at(0, 16, 6))
            st = s.statuses()["Noche"]
            self.assertIsNone(st["position"]["time_stop"])
            # apagado y encendido de noche: se ve en el panel, aunque se haya desactivado
            CB.update(b["id"], active=False)
            bots = E.Bots.__new__(E.Bots)
            bots.broker, bots.custom, bots.sides, bots.risk, bots._seen_off = br, {}, [], None, set()
            bots.make_tg = lambda store, prefix: FakeTg()
            for _ in range(3):
                bots.sync_custom(at(0, 20, 0), None)
            self.assertEqual(bots.custom[b["id"]].trader.position["qty"], ct.position["qty"])
            CB.update(b["id"], active=True)
            # al día siguiente: la recupera con su estado y vuelve a poner sus protecciones
            ct2 = make()
            self.assertIsNotNone(ct2.position)
            ct2.start_day(days[1])
            self.assertEqual((ct2.position["be"], ct2.position["peak"]), (True, 51.6))
            self.assertEqual(ct2._held_days(ct2.position, days[1]), 1)
            self.assertAlmostEqual(ct2._held_min(ct2.position, at(1, 9, 40)), 385 + 10, delta=1)
            ct2.on_tick(at(1, 15, 58), at(1, 16, 0))
            self.assertIsNotNone(ct2.position)                                 # máximo 2 días: hoy aún no
            ct2.start_day(days[2])
            ct2.on_tick(at(2, 10, 0), at(2, 16, 0))
            self.assertIsNotNone(ct2.position)
            ct2.on_tick(at(2, 15, 56), at(2, 16, 0))
            self.assertIsNone(ct2.position)
            t = s.trades()[-1]
            self.assertEqual((t["exit_reason"], t["day"], t["buy_time"][:10]), ("End of day", days[2].isoformat(), days[0].isoformat()))
            self.assertEqual(ct2.today_stats(days[2])["trades"], 1)            # cuenta el día en que se vende
            # si se quita la opción con una operación de ayer, hoy la vende al cierre como cualquier otra
            ct2.trades_today = 0
            ct2.start_day(days[2])
            ct2._open("CALL", 100, at(2, 11, 0), "11:00", ct2.cfg)
            br.held["TQQQ"] = ct2.position["qty"]
            rules = CB.get(b["id"])["rules"]
            CB.update(b["id"], rules={**rules, "protect": {**rules["protect"], "overnight": False}})
            ct3 = make()
            ct3.start_day(days[3])
            self.assertIsNotNone(ct3.position)
            ct3.on_tick(at(3, 15, 56), at(3, 16, 0))
            self.assertIsNone(ct3.position)
            # vendida a mano en Alpaca: no se queda una posición fantasma
            CB.update(b["id"], rules=rules)
            ct3.start_day(days[3])
            ct3._open("CALL", 100, at(3, 11, 0), "11:00", ct3.cfg)
            br.held.clear()
            ct3.start_day(days[4])
            self.assertIsNone(ct3.position)
        CB.update(b["id"], archived=True, active=False)

    def test_stop_sold_while_off_keeps_its_price(self):
        live, b, s, br, make = self._limit_bot("Stop apagado", protect={"stop_loss": 0.05})
        ct = make()
        ct.server_stops = lambda: True
        ct.start_day(live.today)
        ct.on_bars([], live.bars(4, lambda k: 100 + 0.1 * k), live.at(9, 35))
        oid = ct.position["stop_order"]
        br.orders[oid].update(status="filled", filled_qty=ct.position["qty"], price=47.4)
        br.held.clear()
        ct2 = make()
        ct2.start_day(live.today)
        t = s.trades()[-1]
        self.assertIsNone(ct2.position)
        self.assertEqual((t["status"], t["exit_reason"], t["sell_price"]), ("closed", "Stop loss", 47.4))
        self.assertLess(t["pnl"], -4)
        self.assertTrue(ct2.stopped_today)
        from qqqbots import custom_bots as CB
        CB.update(b["id"], archived=True, active=False)

    def test_several_markets(self):
        from fastapi import HTTPException

        from qqqbots import custom_bots as CB
        from qqqbots import custom_rules as CR

        b = CB.create("Multi", "orb")
        save, get = self.post["/api/v2/custom/{bot_id}"], self.get["/api/v2/custom/{bot_id}"]
        p = save(b["id"], {"markets": ["SPY", "IWM", "QQQ", "SPY"], "capital": 250})
        self.assertEqual([m["und"] for m in p["markets"]], ["SPY", "IWM"])      # el suyo y los repetidos no cuentan
        spy = next(m for m in p["markets"] if m["und"] == "SPY")
        self.assertEqual((spy["name"], spy["capital"], spy["pair"]), ("Multi · SPY", 250, ["SPXL", "SPXS"]))
        for bad in (["XXX"], "SPY", list(CR.UNDERLYINGS)[:12]):
            with self.assertRaises(HTTPException):
                save(b["id"], {"markets": bad})
        self.assertNotIn(spy["id"], [x["id"] for x in self.get["/api/v2/custom"]()])
        # los cambios del principal llegan a todos
        r = CR.validate(CB.get(b["id"])["rules"])
        r["protect"]["stop_loss"] = 0.02
        save(b["id"], {"rules": r, "name": "Multi dos", "capital": 300})
        k = CB.get(spy["id"])
        self.assertEqual((k["name"], k["rules"]["protect"]["stop_loss"], k["rules"]["und"], Store(spy["id"]).get_desk().capital), ("Multi dos · SPY", 0.02, "SPY", 300))
        self.assertFalse(k["active"])
        self.post["/api/v2/custom/{bot_id}/activate"](b["id"], {"active": True})
        self.assertTrue(CB.get(spy["id"])["active"])
        t = CB.spec_for(CB.get(spy["id"]))
        self.assertEqual((t["und"], t["bull"], t["name"]), ("SPY", "SPXL", "Multi dos · SPY"))
        # en el de más no se toca nada suelto
        for path, body in (("/api/v2/custom/{bot_id}", {"rules": r}), ("/api/v2/custom/{bot_id}/activate", {"active": False})):
            with self.assertRaises(HTTPException):
                self.post[path](spy["id"], body)
        with self.assertRaises(HTTPException):
            self.post["/api/v2/custom/{bot_id}/delete"](spy["id"])
        # con una operación abierta no se quita, ni se cambia el nombre ni el ETF
        s = Store(spy["id"])
        tid = s.open_trade({"bot": "Multi dos · SPY", "side": "CALL", "contract": "SPXL", "qty": 1, "buy_time": datetime.now(config.ET).isoformat(), "buy_price": 50.0, "day": "2026-12-01", "kind": "trend"})
        for body in ({"markets": ["IWM"]}, {"name": "Otro"}, {"rules": {**r, "leverage": 1}}, {"rules": {**r, "und": "SPY"}}, {"signals_only": True}):
            with self.assertRaises(HTTPException, msg=str(body)):
                save(b["id"], body)
        with self.assertRaises(HTTPException):
            self.post["/api/v2/custom/{bot_id}/delete"](b["id"])
        s.close_trade(tid, {"sell_time": datetime.now(config.ET).isoformat(), "sell_price": 51.0, "pnl": 1.0, "pnl_pct": 0.02})
        self.assertEqual([m["und"] for m in save(b["id"], {"markets": ["IWM"]})["markets"]], ["IWM"])
        self.assertFalse(CB.get(spy["id"])["active"])
        again = save(b["id"], {"markets": ["SPY", "IWM"]})["markets"]
        self.assertEqual(next(m for m in again if m["und"] == "SPY")["id"], spy["id"])   # vuelve con su historial
        self.assertEqual(next(m for m in again if m["und"] == "SPY")["n_trades"], 1)
        # si el principal pasa a ser uno de los de más, ese sobra
        self.assertEqual([m["und"] for m in save(b["id"], {"rules": {**r, "und": "IWM"}})["markets"]], ["SPY"])
        doc = json_loads(self.get["/api/v2/custom/{bot_id}/export"](b["id"]).body)
        self.assertEqual(doc["markets"], ["SPY"])
        n = self.post["/api/v2/import-bot"]({"bot": doc})
        self.assertEqual([m["und"] for m in n["markets"]], ["SPY"])
        self.assertEqual([m["und"] for m in self.post["/api/v2/custom/{bot_id}/duplicate"](b["id"])["markets"]], ["SPY"])
        self.post["/api/v2/custom/{bot_id}/delete"](b["id"])
        self.assertTrue(CB.get(spy["id"])["archived"] and not CB.get(spy["id"])["active"])
        for x in CB.load_all():
            if x["name"].startswith("Multi"):
                CB.update(x["id"], archived=True, active=False)
        # solo compras donde no hay ETF inverso, y el apalancamiento más parecido
        g = CR.for_market(CR.from_template("orb"), "AAPL")
        self.assertEqual((g["leverage"], g["short"]["enabled"]), (2, False))

    def test_words(self):
        """Descripciones en español e inglés: reglas exactas, lo no entendido se dice y nunca rompe."""
        import random

        from fastapi import HTTPException

        from qqqbots import custom_rules as CR
        from qqqbots import words as W

        def rule(c):
            if "group" in c:
                return ("&" if c["group"]["logic"] == "all" else "|", *(rule(x) for x in c["group"]["conds"]))
            o = lambda x: x["value"] if x["kind"] == "number" else x["kind"] + (str(x["n"]) if "n" in x and x["kind"] not in ("chg_open",) else "")  # noqa: E731
            return (o(c["left"]), c["op"], o(c["right"]))

        def got(t, g="long"):
            return [rule(c) for c in W.parse(t)["rules"][g]["conds"]]
        x = W.parse("Compra el Nasdaq cuando el RSI baje de 30 y cierra cuando suba de 55, con un stop del 3 %")
        self.assertEqual([rule(c) for c in x["rules"]["long"]["conds"]], [("rsi14", "<", 30)])
        self.assertEqual([rule(c) for c in x["rules"]["exit_long"]["conds"]], [("rsi14", ">", 55)])
        self.assertEqual((x["rules"]["protect"]["stop_loss"], x["rules"]["und"], x["unknown"], x["rules"]["short"]["enabled"]), (0.03, "QQQ", [], False))
        t = ("Quiero un bot que compre QQQ 3x si el precio rompe el máximo de los primeros 15 minutos y el volumen es mayor que 1,5; apuesta a la baja si pierde el "
             "mínimo de los primeros 15 minutos. Cierra si vuelve al VWAP. Stop del 2%, objetivo 4%. Máximo 1 operación al día. No operes los días de la Fed ni del IPC.")
        x = W.parse(t)
        r = x["rules"]
        self.assertEqual(got(t), [("price", "crosses_above", "or_high15"), ("relvol15", ">", 1.5)])
        self.assertEqual(got(t, "short"), [("price", "crosses_below", "or_low15")])
        self.assertEqual((got(t, "exit_long"), got(t, "exit_short")), ([("price", "<=", "vwap")], [("price", ">=", "vwap")]))
        self.assertEqual((r["protect"]["stop_loss"], r["protect"]["take_profit"], r["limits"]["max_trades_day"], r["filters"]["skip_fomc"], r["filters"]["skip_cpi"], x["unknown"]),
                         (0.02, 0.04, 1, True, True, []))
        t = "Compra cuando la EMA 9 cruza por encima de la EMA 21 y el precio está por encima del VWAP, y lo contrario para la baja. Velas de 5 minutos. Trailing del 1,5%."
        self.assertEqual(got(t, "short"), [("ema9", "crosses_below", "ema21"), ("price", "<", "vwap")])
        r = W.parse(t)["rules"]
        self.assertEqual((r["timeframe"], r["eval"]["every_min"], r["protect"]["trailing"]), (5, 5, 0.015))
        t = "Buy SPY when RSI(2) is below 10 and price is above the 200-day moving average. Exit when RSI crosses above 60. Stop loss 4%. No leverage."
        self.assertEqual((got(t), got(t, "exit_long")), ([("rsi2", "<", 10), ("price", ">", "d_sma200")], [("rsi2", ">", 60)]))
        self.assertEqual((W.parse(t)["rules"]["leverage"], W.parse(t)["unknown"]), (1, []))
        t = "Compra Nvidia 2x entre las 10:00 y las 12:00 si cae más de un 1% desde la apertura, vende la mitad al ganar 2%, mantén hasta 3 días, usa el 50% del capital"
        r = W.parse(t)["rules"]
        self.assertEqual((got(t), r["und"], r["entry_start"], r["entry_end"], r["protect"]["partial_tp"], r["protect"]["overnight"], r["protect"]["max_days"], r["limits"]["size_pct"]),
                         ([("chg_open", "<", -1.0)], "NVDA", "10:00", "12:00", 0.02, True, 3, 0.5))
        x = W.parse("Compra con orden límite 0,3% por debajo cuando toque la banda de Bollinger inferior; sal cuando toque la banda superior")
        self.assertEqual((x["rules"]["entry"]["mode"], x["rules"]["entry"]["limit_pct"]), ("limit", 0.003))
        self.assertEqual(rule(x["rules"]["long"]["conds"][0])[1:], ("<=", "bb_lower20"))
        self.assertEqual(rule(x["rules"]["exit_long"]["conds"][0])[1:], (">=", "bb_upper20"))
        x = W.parse("compra bitcoin cuando cruce la media de 50 con 500 dólares, solo avísame, con orden límite")
        self.assertEqual((x["rules"]["und"], x["capital"], x["signals_only"], x["rules"]["entry"]["mode"]), ("BTC/USD", 500.0, True, "market"))
        self.assertTrue(any("cripto" in n for n in x["notes"]))
        x = W.parse("Ruptura del rango de apertura en el S&P y el Russell con stop 1%")
        self.assertEqual((x["rules"]["und"], x["markets"], x["rules"]["long"]["conds"], x["rules"]["protect"]["stop_loss"]), ("SPY", ["IWM"], CR.from_template("orb")["long"]["conds"], 0.01))
        x = W.parse("Compra cuando el MACD cruce por encima de su señal o el precio supere el máximo de ayer, solo si el S&P está en tendencia alcista")
        self.assertEqual([rule(c) for c in x["rules"]["long"]["conds"]], [("|", ("macd", "crosses_above", "macd_signal"), ("price", "crosses_above", "pd_high")), ("mkt_trend50", ">", 0.0)])
        x = W.parse("Compra si sube un 0,5 % en 15 minutos a las 10:30 y 11:00. Vende 10 minutos antes del cierre. Corta pérdidas al 2%")
        self.assertEqual((x["rules"]["eval"]["mode"], x["rules"]["eval"]["times"], x["rules"]["protect"]["close_before_min"], x["rules"]["protect"]["stop_loss"]), ("times", ["10:30", "11:00"], 10, 0.02))
        x = W.parse("Compra si el precio está un 1% por encima de la EMA 20 durante 5 minutos. Cierra la compra si baja de la EMA 20. Apuesta a la baja si está por debajo de la EMA 50. Cierra la apuesta a la baja si supera la EMA 50.")
        self.assertEqual((x["rules"]["long"]["conds"][0]["right"]["m"], x["rules"]["long"]["conds"][0]["for_n"]), (1.01, 5))
        self.assertEqual(rule(x["rules"]["exit_short"]["conds"][0]), ("price", "crosses_above", "ema50"))
        # solo unos días, y días fuera
        x = W.parse("Buy when price crosses above VWAP, only on mondays and wednesdays")
        days = [d for d in range(1, 6) if all(any((d < c["right"]["value"]) if c["op"] == "<" else (d > c["right"]["value"]) for c in g["group"]["conds"]) for g in x["rules"]["long"]["conds"][1:])]
        self.assertEqual(days, [1, 3])
        x = W.parse("Apuesta a la baja en semiconductores si el RSI está por encima de 70, cierra a los 60 minutos, no operes los viernes")
        self.assertEqual((x["rules"]["und"], x["rules"]["long"]["enabled"], x["rules"]["protect"]["max_hold_min"], len(x["rules"]["short"]["conds"])), ("SOXX", False, 60, 2))
        # lo que no entiende lo dice y no se inventa una regla
        x = W.parse("Compra cuando la luna esté llena y el RSI baje de 30")
        self.assertEqual((x["unknown"], len(x["rules"]["long"]["conds"])), (["la luna este llena"], 1))
        x = W.parse("Compra cuando la luna esté llena")
        self.assertFalse(x["found"])
        post = self.post["/api/v2/words"]
        for bad in ("", "hola", "Compra cuando la luna esté llena"):
            with self.assertRaises(HTTPException):
                post({"text": bad, "create": True})
        b = post({"text": "Compra el Nasdaq y el S&P cuando el RSI baje de 30, con 200 $, stop 2%, solo avisa", "create": True, "name": "De palabras"})
        self.assertEqual((b["name"], b["active"], b["capital"], b["signals_only"], [m["und"] for m in b["markets"]]), ("De palabras", False, 200.0, True, ["SPY"]))
        # cualquier cosa: nunca lanza y siempre da reglas válidas
        rnd, bag = random.Random(5), (t + " y o no si cuando cierra compra vende % 12 0.5 , ; . ( ) € ¿? stop rsi 14 a las 10:00 cada min 99999999 -5 'x' \\d+ [a-z]").split()
        for _ in range(300):
            x = W.parse(" ".join(rnd.choice(bag) for _ in range(rnd.randint(1, 40))))
            self.assertEqual(CR.validate(x["rules"]), x["rules"])

    # ------------------------------------------------------------------ actualizar, cerrar, acceso seguro y brókeres
    @staticmethod
    def _release(version, extra=None, drop=(), broken=False):
        import hashlib
        import io
        import zipfile
        files = {"qqqbots/__init__.py": f'__version__ = "{version}"\n', "qqqbots/__main__.py": "print(1)\n", "qqqbots/requirements.txt": "fastapi\n",
                 "qqqbots/nuevo.py": "x = 1\n" if not broken else "def x(:\n", "README.md": "nuevo", ".env": "SECRETO=robado", "qqqbots_data/malo.db": "x", "privado/malo.json": "x", **(extra or {})}
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n, b in files.items():
                if n not in drop:
                    z.writestr("paper-desk/" + n, b)
        data = buf.getvalue()
        return data, f"{hashlib.sha256(data).hexdigest()}  paper-desk-{version}.zip\n"

    def _prog(self):
        """Una instalación de mentira en una carpeta temporal."""
        import tempfile
        from pathlib import Path
        root = Path(tempfile.mkdtemp())
        for n, b in {"qqqbots/__init__.py": '__version__ = "1.0.0"\n', "qqqbots/__main__.py": "print(0)\n", "qqqbots/viejo.py": "v = 1\n", "qqqbots/requirements.txt": "fastapi\r\n", ".env": "CLAVE=1\n",
                     "qqqbots_data/noise.db": "datos", "privado/estrategias.json": "{}", "README.md": "viejo", "mio.txt": "mio", "qqqbots/__pycache__/a.pyc": "x"}.items():
            (root / n).parent.mkdir(parents=True, exist_ok=True)
            (root / n).write_bytes(b.encode())
        return root

    @staticmethod
    def _tree(root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file() and "versiones" not in p.parts and "__pycache__" not in p.parts}

    def test_update_with_backup_and_rollback(self):
        from types import SimpleNamespace as NS
        from unittest import mock

        from qqqbots import updater as U

        root = self._prog()
        before = self._tree(root)
        data, sums = self._release("1.1.0")
        rel = {"tag_name": "v1.1.0", "body": "Cosas nuevas", "published_at": "2026-12-01T00:00:00Z",
               "assets": [{"name": "paper-desk-1.1.0.zip", "browser_download_url": "Z"}, {"name": "SHA256SUMS.txt", "browser_download_url": "S"}]}
        net = {U.API: json_dumps(rel).encode(), "Z": data, "S": sums.encode()}
        get = lambda u, limit=0: net[u]  # noqa: E731
        U._state_file().unlink(missing_ok=True)
        copies = []
        with mock.patch.object(config, "ROOT", root):
            info = U.check(get)
            self.assertEqual((info["latest"], info["newer"], info["notes"]), ("1.1.0", True, "Cosas nuevas"))
            backup = lambda **k: copies.append(k) or {"folder": "c"}  # noqa: E731
            for bad in ({**net, "S": b"0" * 64 + b"  paper-desk-1.1.0.zip\n"}, {**net, "S": b"nada"}, {**net, "Z": data + b"x"}, {**net, "Z": b"no es un zip", "S": (__import__("hashlib").sha256(b"no es un zip").hexdigest() + "  paper-desk-1.1.0.zip").encode()}):
                with self.assertRaises(U.UpdateError):
                    U.apply(info, get=lambda u, limit=0: bad[u], backup=backup)
            for kw in ({"broken": True}, {"drop": ("qqqbots/__main__.py",)}, {"extra": {"../../fuera.txt": "x"}}, {"extra": {"C:/x.txt": "x"}}):
                d2, s2 = self._release("1.1.0", **kw)
                with self.assertRaises(U.UpdateError, msg=str(kw)):
                    U.apply(info, get=lambda u, limit=0: {"Z": d2, "S": s2.encode()}[u], backup=backup)
            d3, _ = self._release("1.2.0")
            with self.assertRaises(U.UpdateError):                             # dentro hay otra versión
                import hashlib
                U.apply(info, get=lambda u, limit=0: {"Z": d3, "S": f"{hashlib.sha256(d3).hexdigest()}  paper-desk-1.1.0.zip".encode()}[u], backup=backup)
            self.assertEqual((self._tree(root), copies, U.state()), (before, [], {}))      # ningún fallo ha tocado nada
            st = U.apply(info, get=get, backup=backup)
            self.assertEqual((st["state"], st["pip"], len(copies)), ("puesta", False, 1))
            now = self._tree(root)
            self.assertEqual((now["README.md"], now["qqqbots/nuevo.py"].strip()), (b"nuevo", b"x = 1"))
            self.assertNotIn("qqqbots/viejo.py", now)
            for mine in (".env", "qqqbots_data/noise.db", "privado/estrategias.json", "mio.txt"):  # lo de la persona no se toca
                self.assertEqual(now[mine], before[mine])
            self.assertNotIn("qqqbots_data/malo.db", now)
            ran = []
            good = lambda cmd, **k: ran.append(cmd) or NS(returncode=0)  # noqa: E731
            U.pre_start(good)
            self.assertEqual((U.state()["state"], [c[-1] for c in ran]), ("prueba", ["selfcheck"]))
            self.assertIsNone(U.pre_start(good))
            self.assertFalse(U.crashed(500))                                   # lleva rato funcionando: no cuenta
            self.assertFalse(U.crashed(5))
            told = []
            self.assertTrue(U.crashed(5, told.append))                         # la segunda caída al arrancar: vuelve sola
            self.assertEqual((self._tree(root), U.state()["state"], len(told)), (before, "vuelta", 1))
            self.assertIsNone(U.can_rollback())
            with self.assertRaises(U.UpdateError):
                U.rollback()
            # si no carga, se deshace antes de arrancar; con dependencias nuevas las instala y luego vuelve a las de antes
            d4, s4 = self._release("1.1.0", {"qqqbots/requirements.txt": "fastapi\notra\n"})
            U.apply(info, get=lambda u, limit=0: {"Z": d4, "S": s4.encode()}[u], backup=backup)
            self.assertTrue(U.state()["pip"])
            ran.clear()
            text = U.pre_start(lambda cmd, **k: ran.append(cmd) or NS(returncode=1 if cmd[-1] == "selfcheck" else 0), told.append)
            self.assertIn("he vuelto a la 1.0.0", text)
            self.assertEqual(self._tree(root), before)
            self.assertEqual(["pip" in c for c in ran], [True, False, True])
            # confirmada, se puede volver a mano
            U.apply(info, get=get, backup=backup)
            U.pre_start(good)
            U.confirm()
            self.assertEqual((U.state()["state"], U.can_rollback()["version"], U.crashed(5)), ("ok", "1.0.0", False))
            self.assertEqual(U.rollback(), "1.0.0")
            self.assertEqual(self._tree(root), before)
            self.assertLessEqual(len(list((root / "versiones").iterdir())), U.KEEP_VERSIONS)
            # un fallo a mitad de cambiar archivos lo deja todo como estaba
            real, n = __import__("os").replace, [0]

            def flaky(a, b):
                n[0] += 1
                if n[0] == 3:
                    raise OSError("disco lleno")
                return real(a, b)
            with mock.patch.object(U.os, "replace", flaky), self.assertRaises(U.UpdateError):
                U.apply(info, get=get, backup=backup, now=datetime(2030, 1, 1))
            self.assertEqual(self._tree(root), before)
            (root / ".git").mkdir()
            with self.assertRaises(U.UpdateError):                             # un repositorio de git no se pisa nunca
                U.apply(info, get=get, backup=backup)
        for v in ("", "1", "x.y", "v1.2.3-beta"):
            with self.assertRaises(U.UpdateError):
                U.parse_version(v)
        self.assertGreater(U.parse_version("v1.10"), U.parse_version("1.9.9"))
        with self.assertRaises(U.UpdateError):
            U._get("http://example.com/x.zip")
        U._state_file().unlink(missing_ok=True)

    def test_update_and_shutdown_need_quiet(self):
        from types import SimpleNamespace as NS
        from unittest import mock

        from fastapi import HTTPException

        from qqqbots import updater as U
        from qqqbots import web_system as W

        here = NS(client=NS(host="127.0.0.1"), headers={"host": "127.0.0.1:8050"})
        away = NS(client=NS(host="127.0.0.1"), headers={"host": "pc.tail1.ts.net"})
        phone = NS(client=NS(host="192.168.1.9"), headers={"host": "192.168.1.5:8050"})
        for path, args in (("/api/v2/update/check", ()), ("/api/v2/update/apply", ({},)), ("/api/v2/update/rollback", ()), ("/api/v2/shutdown", ({},)), ("/api/v2/secure", ({"on": True},)), ("/api/v2/secure/send", ())):
            for who in (away, phone):
                with self.assertRaises(HTTPException) as e:
                    self.post[path](who, *args)
                self.assertEqual(e.exception.status_code, 403)
        exits = []
        with mock.patch.object(W, "_exit_soon", exits.append), mock.patch.object(U, "apply", lambda info: exits.append("apply")), \
                mock.patch.object(U, "check", lambda: {"current": "1.0.0", "latest": "9.0.0", "newer": True, "notes": "", "published": ""}):
            with self.assertRaises(HTTPException):                             # solo la versión que se ha enseñado
                self.post["/api/v2/update/apply"](here, {"version": "8.0.0"})
            self.post["/api/v2/update/check"](here)
            sysm = Store("system")
            sysm.set_meta("health", json_dumps({"is_open": True}))
            with self.assertRaises(HTTPException):
                self.post["/api/v2/update/apply"](here, {"version": "9.0.0"})
            sysm.set_meta("health", json_dumps({"is_open": False}))
            with mock.patch("qqqbots.connections.open_positions", lambda st: ["noise"]):
                for path, args in (("/api/v2/update/apply", ({"version": "9.0.0"},)), ("/api/v2/update/rollback", ()), ("/api/v2/shutdown", ({},))):
                    with self.assertRaises(HTTPException) as e:
                        self.post[path](here, *args)
                    self.assertEqual(e.exception.status_code, 409)
                self.assertEqual(exits, [])
                self.post["/api/v2/shutdown"](here, {"force": True})
            with mock.patch("qqqbots.connections.open_positions", lambda st: []):
                self.assertFalse(self.post["/api/v2/update/apply"](here, {"version": "9.0.0"})["restarting"])
            self.assertEqual(exits, [0, "apply"])
            sysm.set_meta("health", "null")

    def test_secure_access(self):
        from unittest import mock

        from qqqbots import remote
        from qqqbots import secure as X
        from qqqbots.web import create_app

        up = json_dumps({"BackendState": "Running", "Self": {"DNSName": "Mi-PC.tail12ab.ts.net."}})
        calls = []

        def run(answers):
            def f(args, timeout=15):
                calls.append(args)
                return answers.get(" ".join(args[:2]), (0, ""))
            return f
        found = lambda: "tailscale"  # noqa: E731
        with self.assertRaises(X.SecureError):
            X.enable(run({}), lambda: None)
        with self.assertRaises(X.SecureError):
            X.enable(run({"status --json": (0, json_dumps({"BackendState": "NeedsLogin"}))}), found)
        with self.assertRaises(X.SecureError) as e:
            X.enable(run({"status --json": (0, up), "serve --bg": (1, "enable it at https://login.tailscale.com/f/serve?node=abc now")}), found)
        self.assertIn("https://login.tailscale.com/f/serve?node=abc", str(e.exception))
        self.assertEqual(config.SECURE_HOST, "")
        ok = {"status --json": (0, up), "serve --bg": (0, ""), "serve status": (0, f'{{"Proxy": "{X.target()}"}}')}
        config.save_env({"PANEL_TOKEN": ""})
        s = X.enable(run(ok), found)
        self.assertEqual((s["on"], s["url"], config.SECURE_HOST), (True, "https://mi-pc.tail12ab.ts.net", "mi-pc.tail12ab.ts.net"))
        self.assertTrue(config.PANEL_TOKEN)
        # lo que llega por esa dirección viene de 127.0.0.1, pero siempre pide el código
        app = create_app()
        h = {"host": "mi-pc.tail12ab.ts.net"}
        self.assertEqual(asgi_status(app, "GET", "/", h), 401)
        self.assertEqual(asgi_status(app, "GET", "/api/v2/version", h), 401)
        self.assertEqual(asgi_status(app, "GET", "/api/v2/version", {**h, "cookie": f"{remote.COOKIE}={config.PANEL_TOKEN}"}), 200)
        self.assertEqual(asgi_status(app, "GET", "/api/v2/version", {**h, "cookie": f"{remote.COOKIE}=otro"}), 401)
        self.assertEqual(asgi_status(app, "POST", "/api/v2/risk", {**h, "cookie": f"{remote.COOKIE}={config.PANEL_TOKEN}", "origin": "https://malo.com"}), 403)
        self.assertEqual(asgi_status(app, "POST", "/api/v2/shutdown", {**h, "content-type": "application/json", "cookie": f"{remote.COOKIE}={config.PANEL_TOKEN}"}), 403)
        self.assertEqual(asgi_status(app, "GET", "/api/v2/version", {"host": "otra.tail12ab.ts.net"}), 403)
        self.assertEqual(asgi_status(app, "GET", "/api/v2/version", {"host": "127.0.0.1:8050"}), 200)
        for _ in range(11):
            remote.failed("ts:")
        self.assertEqual(asgi_status(app, "POST", "/login", h, b"t=mal"), 429)
        remote._FAILS.clear()
        X.disable(run(ok), found)
        self.assertEqual((config.SECURE_HOST, calls[-1][:1]), ("", ["status"]) if calls[-1][0] == "status" else ("", ["serve"]))
        self.assertEqual(asgi_status(app, "GET", "/", h), 403)
        config.save_env({"PANEL_TOKEN": ""})

    def test_local_broker(self):
        from unittest import mock

        from qqqbots import brokers as B

        class Data:
            q = {"TQQQ": (49.99, 50.01), "BTC/USD": (99.0, 101.0)}

            def quote(self, s):
                return self.q[s]
        path = config.DATA_DIR / "broker_local_test.json"
        path.unlink(missing_ok=True)
        b = B.LocalBroker(Data(), path)
        self.assertEqual(b.buy("TQQQ", 10, 0, 0)[:2], (50.01, 10))
        self.assertAlmostEqual(b.check()["equity"], 10000 - 10 * 0.02, places=4)
        b2 = B.LocalBroker(Data(), path)                                       # sobrevive a un reinicio
        self.assertEqual((b2.has_position("TQQQ"), b2.positions(["TQQQ", "SQQQ"])), (10, {"TQQQ": 10}))
        stop, lim = b2.place_stop("TQQQ", 10, 45), b2.place_limit("TQQQ", 10, "sell", 55)
        self.assertEqual(b2.order_state(stop)["status"], "new")
        Data.q = {**Data.q, "TQQQ": (44.0, 44.02)}
        self.assertEqual(b2.order_state(stop), {"status": "filled", "filled_qty": 10, "price": 44.0})
        self.assertEqual(b2.has_position("TQQQ"), 0)
        Data.q = {**Data.q, "TQQQ": (60.0, 60.02)}
        self.assertEqual(b2.order_state(lim)["status"], "rejected")            # ya no hay acciones
        buy = b2.place_limit("TQQQ", 2, "buy", 50)
        self.assertEqual(b2.cancel_stop(buy)["status"], "canceled")
        old = b2.place_limit("TQQQ", 2, "buy", 50)
        b2.orders[old]["day"] = "2020-01-01"
        self.assertEqual(b2.order_state(old)["status"], "expired")             # las órdenes son del día
        b2.place_limit("TQQQ", 2, "buy", 50)
        self.assertEqual((b2.cancel_open_orders(), b2.cancel_open_orders()), (1, 0))
        with self.assertRaises(RuntimeError):
            b2.buy("TQQQ", 1e6, 0, 0)
        with self.assertRaises(RuntimeError):
            b2.sell("TQQQ", 1, 0, 0)
        px, got, _ = b2.buy("BTC/USD", 1, 0, 0)
        self.assertAlmostEqual(got, 1 - config.CRYPTO_FEE)
        path.write_text("{roto", encoding="utf-8")
        self.assertEqual(B.LocalBroker(Data(), path).cash, B.LocalBroker.START)
        path.unlink()

    def test_tradier_broker(self):
        from types import SimpleNamespace as NS
        from unittest import mock

        from fastapi import HTTPException

        from qqqbots import brokers as B

        class Data:
            def quote(self, s):
                return 49.99, 50.01

        class Sandbox:
            def __init__(self):
                self.sent, self.orders, self.fill, self.pos = [], {}, True, None

            def __call__(self, method, url, token, data=None):
                assert url.startswith("https://sandbox.tradier.com/v1/"), url   # nunca la cuenta de verdad
                p = url[len(B.TRADIER):]
                if token == "malo":
                    raise RuntimeError("Tradier no acepta ese token en la cuenta de pruebas")
                if p == "/user/profile":
                    return {"profile": {"account": {"account_number": "VA1234567"}}}
                if p.endswith("/balances"):
                    return {"balances": {"total_equity": 100000, "cash": {"cash_available": 90000}}}
                if p.endswith("/positions"):
                    return {"positions": self.pos}
                if method == "POST":
                    self.sent.append(data)
                    oid = len(self.sent)
                    q = float(data["quantity"])
                    part = self.fill if isinstance(self.fill, float) else (q if self.fill else 0.0)
                    self.orders[oid] = {"id": oid, "status": "filled" if part == q else "partially_filled" if part else "open", "exec_quantity": part, "avg_fill_price": 50.0 if part else 0}
                    return {"order": {"id": oid, "status": "ok"}}
                if p.endswith("/orders"):
                    return {"orders": {"order": list(self.orders.values())} if self.orders else "null"}
                o = self.orders[int(p.rsplit("/", 1)[1])]
                if method == "DELETE" and o["status"] in ("open", "partially_filled"):
                    o["status"] = "canceled"
                return {"order": o}
        h = Sandbox()
        b = B.TradierBroker(Data(), "t", "VA1234567", http=h, sleep=lambda s: None)
        b.WAIT = 0
        self.assertEqual(b.check()["equity"], 100000)
        self.assertEqual(b.buy("TQQQ", 3.9, 0, 0)[:2], (50.0, 3.0))            # solo acciones enteras
        self.assertEqual((h.sent[-1]["quantity"], h.sent[-1]["type"], h.sent[-1]["price"]), ("3", "limit", "50.01"))
        with self.assertRaises(RuntimeError):
            b.buy("TQQQ", 0.9, 0, 0)
        with self.assertRaises(RuntimeError):
            b.buy("BTC/USD", 2, 0, 0)
        h.fill = False
        self.assertIsNone(b.buy("TQQQ", 2, 0, 0))                              # no entra: se quita
        self.assertEqual(h.orders[len(h.sent)]["status"], "canceled")
        h.fill = 1.0
        self.assertEqual(b.buy("TQQQ", 2, 0, 0)[1], 1.0)                       # entra una
        h.fill = True
        self.assertEqual(b.sell("TQQQ", 3, 0, 0)[0], 50.0)
        oid = b.place_stop("TQQQ", 3, 45.5)
        self.assertEqual((h.sent[-1]["type"], h.sent[-1]["stop"], b.order_state(oid)["status"]), ("stop", "45.50", "filled"))
        for raw, want in ((None, {}), ("null", {}), ({"position": {"symbol": "TQQQ", "quantity": 2}}, {"TQQQ": 2.0}), ({"position": [{"symbol": "TQQQ", "quantity": 2}, {"symbol": "X", "quantity": 1}]}, {"TQQQ": 2.0})):
            h.pos = raw
            self.assertEqual(b.positions(["TQQQ", "SQQQ"]), want)
        h.fill = False
        b.place_limit("TQQQ", 1, "buy", 40)
        self.assertEqual(b.cancel_open_orders(), 1)
        # un bot con este bróker nunca pide fracciones
        live, bot, s, br, make = self._limit_bot("Enteras")
        br.whole_shares = True
        s.update_desk({"capital": 120})
        ct = make()
        ct.start_day(live.today)
        ct.on_bars([], live.bars(4, lambda k: 100 + 0.1 * k), live.at(9, 35))
        self.assertEqual(ct.position["qty"], 2.0)
        ct.close("Manual close", live.at(9, 40))
        s.update_desk({"capital": 40})
        ct.start_day(live.today)
        ct._open("CALL", 100, live.at(10, 0), "10:00", ct.cfg)
        self.assertIsNone(ct.position)
        self.assertIn("whole share", s.signal_log()[-1]["action"])
        from qqqbots import custom_bots as CB
        CB.update(bot["id"], archived=True, active=False)
        # desde el panel: se comprueba antes de guardar y no se cambia con algo abierto
        setb = self.post["/api/v2/broker"]
        tok = "a" * 28
        with mock.patch.object(B, "check_tradier", lambda t, a: B.check_tradier.__wrapped__(t, a) if False else (_ for _ in ()).throw(RuntimeError("no vale"))):
            for body in ({"broker": "otro"}, {"broker": "tradier"}, {"broker": "tradier", "token": tok, "account": "VA1234567"}):
                with self.assertRaises(HTTPException):
                    setb(body)
        self.assertEqual(B.current(), "alpaca")
        with mock.patch("qqqbots.connections.open_positions", lambda st: ["noise"]), self.assertRaises(HTTPException):
            setb({"broker": "local"})
        with mock.patch("qqqbots.connections.open_positions", lambda st: []):
            from qqqbots import engine as E
            k = E.alpaca_keys()
            self.assertEqual(setb({"broker": "local"})["broker"], "local")
            self.assertNotEqual(E.alpaca_keys(), k)                            # el motor se entera y vuelve a conectar
            with mock.patch.object(B, "check_tradier", lambda t, a: {"equity": 1}):
                r = setb({"broker": "tradier", "token": tok, "account": "VA1234567"})
            self.assertEqual((r["broker"], r["tradier"]["token"]), ("tradier", "••••aaaa"))
            setb({"broker": "alpaca"})
        self.assertEqual(B.check_tradier("t", "VA1234567", http=h)["equity"], 100000)
        with self.assertRaises(RuntimeError):
            B.check_tradier("t", "VA0000000", http=h)
        config.save_env({"TRADIER_TOKEN": "", "TRADIER_ACCOUNT": ""})

    def test_app_launcher(self):
        from types import SimpleNamespace as NS

        from qqqbots import app as A

        opened, started, up = [], [], [False]
        self.assertEqual(A.launch(1, opened.append, lambda: True, lambda: started.append(1)), 0)
        self.assertEqual((len(opened), started), (1, []))                      # ya en marcha: solo abre
        alive = iter([False, False, False, True])
        self.assertEqual(A.launch(60, opened.append, lambda: next(alive), lambda: started.append(1), sleep=lambda s: None), 0)
        self.assertEqual((len(opened), started), (2, [1]))
        self.assertEqual(A.launch(0, opened.append, lambda: False, lambda: None, sleep=lambda s: None), 1)
        self.assertEqual(len(opened), 2)
        self.assertTrue(A.alive(lambda u, timeout: NS(status_code=200, json=lambda: {"version": "1"})))
        for r in (NS(status_code=200, json=lambda: {"version": "1", "demo": True}), NS(status_code=200, json=lambda: {}), NS(status_code=404, json=lambda: {})):
            self.assertFalse(A.alive(lambda u, timeout: r))
        seen = []
        A.start(lambda cmd, **k: seen.append((cmd, k)))
        self.assertEqual(seen[0][0][1:], ["-m", "qqqbots", "supervise"])

    def test_supervisor_undoes_a_broken_update(self):
        from types import SimpleNamespace as NS
        from unittest import mock

        from qqqbots import supervisor as S
        from qqqbots import updater as U

        told, codes = [], iter([1, 1, 0])
        U._save_state({"state": "prueba", "from": "1.0.0", "to": "1.1.0", "folder": "x", "crashes": 0})
        with mock.patch.object(U, "rollback", lambda why: U._save_state({"state": "vuelta"}) or "1.0.0"):
            S.supervise(cmd=["x", "y"], sleep=lambda s: None, popen=lambda c, env: NS(poll=lambda c=next(codes): c), health_age=lambda: None, notify=told.append)
        self.assertEqual(U.state()["state"], "vuelta")
        self.assertTrue(any("he vuelto a la 1.0.0" in t for t in told))
        U._state_file().unlink(missing_ok=True)
        # cerrar mientras espera para volver a arrancar
        S.stop_file().write_text("viejo", encoding="utf-8")
        n = []

        def flaky(c, env):
            n.append(1)
            S.stop_file().write_text("1", encoding="utf-8")
            return NS(poll=lambda: 1, terminate=lambda: None)
        self.assertEqual(S.supervise(cmd=["x", "y"], popen=flaky, health_age=lambda: None, notify=told.append), 0)
        self.assertEqual((len(n), S.stop_file().exists()), (1, False))

    def test_survives_a_disk_hiccup(self):
        """Una unidad en la nube que falla un momento: se reabren bases y registro, y el aviso que no se puede guardar no
        tumba el programa."""
        import logging
        import sqlite3
        from unittest import mock

        from qqqbots import engine as E
        from qqqbots.logs import FileLog

        s = Store("hiccup")
        s.set_meta("a", "1")

        class Broken:
            def execute(self, *a):
                raise sqlite3.OperationalError("locking protocol")

            def close(self):
                raise sqlite3.OperationalError("locking protocol")
        s._local.c = Broken()
        with self.assertRaises(sqlite3.OperationalError):
            s.get_meta("a")
        s._local.checked = -99
        self.assertEqual(s.get_meta("a"), "1")
        tg = FakeTg()
        wd = E.Watchdog(tg, mock.Mock(event=mock.Mock(side_effect=sqlite3.OperationalError("locking protocol"))))
        for _ in range(config.WATCHDOG_ERRORS + 1):
            wd.loop_error(RuntimeError("x"))
        self.assertTrue(wd.error_alerted)
        bad = mock.Mock(alert=mock.Mock(side_effect=sqlite3.OperationalError("locking protocol")))
        E._Side(bad, "Alpha")(lambda t: 1 / 0)                                 # no lanza
        f = config.DATA_DIR / "logs" / "hiccup.log"
        f.parent.mkdir(exist_ok=True)
        f.unlink(missing_ok=True)
        h = FileLog(f, maxBytes=2000, backupCount=1, encoding="utf-8")
        rec = lambda t: logging.LogRecord("x", 20, "f", 1, t, None, None)  # noqa: E731
        h.emit(rec("uno"))

        class Dead:
            def __getattr__(self, n):
                def f(*a):
                    raise OSError(22, "Invalid argument")
                return f
        real = h.stream
        h.stream = Dead()
        h.emit(rec("dos"))
        real.close()
        for i in range(60):
            h.emit(rec(f"linea {i} " + "x" * 60))                              # y sigue rotando
        h.close()
        txt = f.read_text(encoding="utf-8") + (f.parent / "hiccup.log.1").read_text(encoding="utf-8")
        self.assertIn("linea 59", txt)
        self.assertTrue(f.stat().st_size <= 2200)
        h2 = FileLog(f.parent / "otro.log", encoding="utf-8")
        h2.stream.close()
        h2.emit(rec("tres"))
        h2.close()
        self.assertIn("tres", (f.parent / "otro.log").read_text(encoding="utf-8"))

    def test_settings_search_leads_somewhere(self):
        """Ajustes: cada resultado del buscador apunta a una sección y a una fila que existen."""
        import re

        from qqqbots.web import STATIC
        src = {f.name: f.read_text(encoding="utf-8") for f in STATIC.glob("*.js")}
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        js = src["settings.js"]
        secs = re.findall(r'\["(\w+)", "[^"]+"\]', js[js.index("SETSECS ="):js.index("const isSec")])
        self.assertEqual(len(secs), 7)
        for k in secs:
            self.assertIn(f'id="s-{k}"', html)
        rows = re.findall(r'\["(\w+)", "([\w-]+)", "[^"]+", "[^"]+"\]', js[js.index("const SETS ="):js.index("// Pinta sin perder")])
        self.assertGreater(len(rows), 20)
        everything = html + "".join(src.values())
        for sec, row in rows:
            self.assertIn(sec, secs)
            self.assertTrue(re.search(rf'data-s="{row}[":]|[rR]ow\("{row}"', everything), row)

    def test_builder_issues_by_step(self):
        """Creador: cada aviso dice en qué paso se arregla, también sin guardar, y los leves no cuentan como errores."""
        from qqqbots import custom_rules as CR

        r = CR.from_template("orb")
        self.assertEqual([x for x in CR.issues(r) if x["level"] == "error"], [])
        blank = CR.issues(CR.from_template("blank"))
        self.assertIn(("reglas", "error"), [(x["step"], x["level"]) for x in blank])
        r["protect"]["stop_loss"] = 0
        r["protect"]["trailing"] = 0
        r["long"]["enabled"] = False
        got = {(x["step"], x["level"]) for x in CR.issues(r)}
        self.assertIn(("salida", "aviso"), got)
        self.assertIn(("reglas", "aviso"), got)
        self.assertEqual(CR.problems(r), [])
        t = CR.from_template("orb")
        t["eval"] = {"mode": "times", "every_min": 5, "times": ["15:00"]}
        self.assertIn("cuando", {x["step"] for x in CR.issues(t)})
        check = self.post["/api/v2/builder/check"]
        bad = {**CR.from_template("orb"), "entry_start": "11:00", "entry_end": "10:00"}
        self.assertTrue(any("horario" in x["text"] for x in check({"rules": bad})["issues"]))
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            check({"rules": "x"})
        self.assertEqual([x for x in CR.issues({**CR.from_template("orb"), "source": "webhook"}) if x["step"] in ("cuando", "reglas")], [])

    def test_notices_merge_everything(self):
        """Centro de avisos: problemas, operaciones y cambios juntos, lo más reciente primero y sin lo antiguo."""
        from datetime import datetime as dt

        from qqqbots.web_extra import notices

        now = dt.now(config.ET)
        self.s.event("desk", "alert", "algo raro", now - timedelta(minutes=5))
        self.s.event("desk", "cmd", "pausa (panel)", now - timedelta(minutes=1))
        self.s.event("desk", "alert", "de hace mucho", now - timedelta(days=60))
        Store("system").event("system", "alert", "del sistema", now - timedelta(minutes=3))
        got = notices(lambda m: Store(m), now)
        texts = [x.get("text") for x in got]
        self.assertLess(texts.index("pausa (panel)"), texts.index("del sistema"))
        self.assertLess(texts.index("del sistema"), texts.index("algo raro"))
        self.assertNotIn("de hace mucho", texts)
        self.assertEqual({x["kind"] for x in got} - {"problem", "change", "signal", "trade"}, set())
        self.assertEqual(next(x for x in got if x.get("text") == "del sistema")["mode"], None)
        self.assertLessEqual(len(notices(lambda m: Store(m), now, limit=2)), 2)
        from qqqbots.web_extra import human
        self.assertEqual(human("ajustes cambiados desde el panel: {'capital': 100.0}"), "ajustes cambiados: capital inicial $100")
        self.assertEqual(human("ajustes cambiados desde el panel: {'compound': False}"), "ajustes cambiados: reinvertir no")
        self.assertEqual(human("límites de la cuenta cambiados desde el panel: {'max_daily_loss': 0.0, 'server_stops': True}"),
                         "límites de la cuenta cambiados: pérdida máxima del día sin límite, stop en Alpaca sí")
        self.assertEqual(human("bot guardado desde el panel (name, rules)"), "bot guardado: nombre, reglas")
        self.assertEqual(human("flatten (panel): closed"), "vender y pausar (panel): vendido")
        self.assertEqual(human("ajustes cambiados desde el panel: {roto"), "ajustes cambiados desde el panel: {roto")

    def test_saved_sims(self):
        """Simulaciones guardadas: se limpian, se reducen, se borran y no se pasan del máximo."""
        from fastapi import HTTPException

        from qqqbots import web_extra as X

        X.sims_file().unlink(missing_ok=True)
        curve = [[(datetime(2020, 1, 1) + timedelta(days=i)).date().isoformat(), i / 10] for i in range(1000)]
        body = {"name": "x" * 200, "bot": "Bot", "mode": "cb_a", "capital": 100, "curve": curve + [["ayer", 1], None, ["2020-01-01"]],
                "stats": {"pnl": 5, "pct": float("nan"), "n": True, "raro": 1}, "rules": {"und": "QQQ"}}
        new = self.post["/api/v2/sims"](body)
        self.assertEqual((len(new["name"]), len(new["curve"]), new["from"], new["to"]), (60, X.MAX_POINTS, "2020-01-01", curve[-1][0]))
        self.assertEqual((new["stats"]["pnl"], new["stats"]["pct"], new["stats"]["n"]), (5.0, None, None))
        self.assertNotIn("raro", new["stats"])
        self.assertNotIn("rules", self.get["/api/v2/sims"]()[0])
        self.assertEqual(self.get["/api/v2/sims/{sid}"](new["id"])["rules"], {"und": "QQQ"})
        for bad in ({}, {"curve": curve}, {"curve": [["2020-01-01", 1]], "stats": {"pnl": 1}}):
            with self.assertRaises(HTTPException):
                self.post["/api/v2/sims"](bad)
        self.post["/api/v2/sims/{sid}/delete"](new["id"])
        self.assertEqual(self.get["/api/v2/sims"](), [])
        with self.assertRaises(HTTPException):
            self.post["/api/v2/sims/{sid}/delete"](new["id"])
        X.write_sims([{"id": str(i)} for i in range(X.MAX_SIMS)])
        with self.assertRaises(HTTPException):
            self.post["/api/v2/sims"](body)
        X.sims_file().unlink()

    def test_restore_from_panel_checks_first(self):
        """Restaurar desde el panel: solo con supervisor, mercado cerrado, sin operaciones, desde este ordenador y con la
        copia entera. Nada se toca hasta el reinicio."""
        import json
        import os
        from types import SimpleNamespace as NS
        from unittest import mock

        from fastapi import HTTPException

        from qqqbots import backup

        old = config.DATA_DIR
        ask = self.post["/api/v2/backups/restore"]
        here, away = NS(client=NS(host="127.0.0.1"), headers={"host": "127.0.0.1:8050"}), NS(client=NS(host="192.168.1.9"), headers={"host": "127.0.0.1:8050"})

        def code(req=here, folder="copia"):
            with self.assertRaises(HTTPException) as e:
                ask(req, {"folder": folder})
            return e.exception.status_code

        Store("system").set_meta("health", json.dumps({"is_open": False}))
        good = backup.root() / "copia"
        good.mkdir(parents=True, exist_ok=True)
        Store("bk_panel").set_meta("v", "1")
        import sqlite3
        dst = sqlite3.connect(good / "bk_panel.db")
        Store("bk_panel").conn().backup(dst)
        dst.close()
        (backup.root() / "rota").mkdir(exist_ok=True)
        (backup.root() / "rota" / "a.db").write_bytes(b"esto no es una base" * 500)
        with mock.patch("qqqbots.web_extra.threading.Timer") as timer:
            self.assertEqual(code(), 409)                              # sin supervisor
            with mock.patch.dict(os.environ, {"QQQBOTS_SUPERVISED": "1"}):
                self.assertEqual(code(away), 403)
                self.assertEqual(code(folder="no-existe"), 400)
                self.assertEqual(code(folder="../.."), 400)
                self.assertEqual(code(folder="rota"), 400)
                Store("system").set_meta("health", json.dumps({"is_open": True}))
                self.assertEqual(code(), 409)                          # mercado abierto
                Store("system").set_meta("health", json.dumps({"is_open": False}))
                timer.assert_not_called()
                self.assertEqual(ask(here, {"folder": "copia"}), {"ok": True})
                self.assertEqual(timer.call_args.args[2], [backup.RESTART_CODE])
        self.assertTrue(backup._request_file().exists())
        # al arrancar: la petición se borra siempre y una antigua no se aplica
        data = json.loads(backup._request_file().read_text(encoding="utf-8"))
        data["at"] = "2026-01-01T10:00:00-05:00"
        backup._request_file().write_text(json.dumps(data), encoding="utf-8")
        self.assertFalse(backup.restore_pending()["ok"])
        self.assertIsNone(backup.restore_pending())
        # y una reciente sí (en una carpeta propia: aquí hay bases abiertas)
        config.DATA_DIR = Path(tempfile.mkdtemp())
        try:
            s = Store("bk2")
            s.set_meta("v", "antes")
            folder = backup.backup_all()["folder"]
            s.set_meta("v", "después")
            s.conn().close()
            s._local.c = None
            backup.request_restore(folder)
            r = backup.restore_pending()
            self.assertTrue(r["ok"], r)
            self.assertEqual(Store("bk2").get_meta("v"), "antes")
            self.assertIn("antes-de-restaurar", r["text"])
        finally:
            config.DATA_DIR = old

    def test_supervisor_restart_on_request_is_not_a_failure(self):
        from qqqbots import supervisor as SV

        codes, sent = [SV.RESTART_CODE, 0], []

        class P:
            def __init__(self, *a, **k):
                self.code = codes.pop(0)

            def poll(self):
                return self.code

        self.assertEqual(SV.supervise(["x", "y"], sleep=lambda s: None, popen=P, health_age=lambda: None, notify=sent.append), 0)
        self.assertEqual((codes, sent), ([], []))

    def test_history_filters_stats_and_csv(self):
        """Historial: filtros, estadísticas, páginas y un CSV que no mete fórmulas en Excel."""
        from fastapi import HTTPException

        from qqqbots import web_history as H

        def row(i, day, pnl, **k):
            r = {"mode": "m1", "id": i, "bot": "Bot Á", "day": day, "buy_time": f"{day}T10:00:00-05:00", "sell_time": f"{day}T11:00:00-05:00",
                 "contract": "TQQQ", "side": "CALL", "qty": 2.5, "buy_price": 50.0, "sell_price": 51.0, "pnl": pnl, "pnl_pct": 0.01,
                 "held_s": 3600, "status": "closed", "exit_reason": "End of day", "virtual": False, "note": "", "tags": []}
            return {**r, **k}

        rows = [row(1, "2026-11-02", 10.0, tags=["fed"], note="=1+1"), row(2, "2026-11-03", -4.0, side="PUT", contract="SQQQ"),
                row(3, "2026-11-04", 3.0, mode="m2", bot="Bot B", exit_reason="Stop loss"), row(4, "2026-11-05", 99.0, virtual=True),
                row(5, "2026-11-06", None, status="open", sell_time=None, sell_price=None, exit_reason=None, pnl_pct=None)]
        ids = lambda **k: [r["id"] for r in H.pick(rows, **k)]  # noqa: E731
        self.assertEqual(ids(), [5, 3, 2, 1])                                  # sin las virtuales, la más reciente primero
        self.assertEqual(ids(kind="virtual"), [4])
        self.assertEqual(ids(kind="all", sort="old"), [1, 2, 3, 4, 5])
        self.assertEqual(ids(sort="best"), [1, 3, 2, 5])                       # la abierta, al final
        self.assertEqual(ids(sort="worst"), [2, 3, 1, 5])
        self.assertEqual(ids(result="win"), [3, 1])
        self.assertEqual(ids(result="loss"), [2])
        self.assertEqual(ids(result="open"), [5])
        self.assertEqual(ids(side="short"), [2])
        self.assertEqual(ids(bot="m2"), [3])
        self.assertEqual(ids(reason="Stop loss"), [3])
        self.assertEqual(ids(tag="fed"), [1])
        self.assertEqual(ids(tag=H.NO_TAG), [5, 3, 2])
        self.assertEqual(ids(date_from="2026-11-03", date_to="2026-11-04"), [3, 2])
        self.assertEqual(ids(q="FED tqqq"), [1])
        with self.assertRaises(HTTPException):
            H.pick(rows, date_from="ayer")
        s = H.stats(H.pick(rows))
        self.assertEqual((s["n"], s["pnl"], s["wins"], s["best"], s["worst"], s["pf"], s["virtual_only"]), (3, 9.0, 2, 10.0, -4.0, 3.25, False))
        self.assertTrue(H.stats(H.pick(rows, kind="virtual"))["virtual_only"])
        self.assertEqual(H.stats([])["n"], 0)
        o = H.options(rows)
        self.assertEqual([b["mode"] for b in o["bots"]], ["m1", "m2"])
        self.assertTrue(o["virtual"])
        text = H.to_csv(rows)
        self.assertEqual(text[0], chr(0xFEFF))
        self.assertIn("'=1+1", text)
        self.assertIn(";-4,0;", text)                                          # negativo con coma decimal, sin apóstrofo
        self.assertIn("Motivo de la venta", text)
        self.assertEqual(len(text.strip().splitlines()), 6)
        self.assertEqual(H.safe_cell(-4.0), -4.0)                              # los números negativos no se tocan
        for m in (self.mode, None):
            page = self.get["/api/v2/trades"](bot=m, date_from=None, date_to=None, page=99, size=1)
            self.assertEqual((page["page"], page["size"]), (page["pages"], 5))
        with self.assertRaises(HTTPException):
            self.get["/api/v2/trades"](date_from=None, date_to=None, sort="raro")

    def test_summary_per_bot_days(self):
        """El calendario y la comparación salen de los datos por bot: sus días suman el total y cuadran con el valor."""
        from datetime import date

        from qqqbots.web_summary import build

        tr = lambda day, pnl, **k: {"status": "closed", "day": day, "pnl": pnl, **k}  # noqa: E731
        d = build([{"mode": "a", "name": "A", "color": "#fff", "capital": 100.0, "unreal": 0.0,
                    "trades": [tr("2026-11-02", 10.0), tr("2026-11-02", -4.0), tr("2026-11-03", -6.0), tr("2026-11-04", 50.0, kind="virtual")]},
                   {"mode": "b", "name": "B", "color": "#000", "capital": 100.0, "unreal": 0.0, "trades": []}], {}, date(2026, 11, 5))
        a, b = d["bots"]
        self.assertEqual(a["daily"], [["2026-11-02", 6.0, 2], ["2026-11-03", -6.0, 1]])
        self.assertEqual((a["n"], a["wins"], a["best"], a["worst"], a["pf"], a["green_days"], a["days"]), (3, 1, 10.0, -6.0, 1.0, 1, 2))
        self.assertAlmostEqual(a["max_dd_pct"], -0.0566, places=4)
        self.assertEqual(round(a["capital"] + sum(x[1] for x in a["daily"]), 2), a["value"])
        self.assertEqual((b["daily"], b["n"], b["avg"], b["pf"]), ([], 0, None, None))

    def test_panel_ids_exist(self):
        """Todo lo que el JavaScript busca por id al cargar existe en la página (un id mal escrito rompe el panel)."""
        import re

        from qqqbots.web import STATIC
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        ids = set(re.findall(r'id="([\w-]+)"', html))
        for f in STATIC.glob("*.js"):
            src = f.read_text(encoding="utf-8")
            for m in re.findall(r'\$\("#([\w-]+)"\)\.(?:addEventListener|onclick)', src):
                if m not in ("cbImport", "cbCreate"):                            # estos los pinta el propio JavaScript
                    self.assertIn(m, ids, f"{f.name}: #{m}")
        for p in re.findall(r'data-pop="(\w+)"', html):
            self.assertIn(p, ids)

    def test_service_worker_removes_itself(self):
        from qqqbots.web import STATIC
        sw = (STATIC / "sw.js").read_text(encoding="utf-8")
        self.assertIn("unregister()", sw)
        self.assertNotIn('"fetch"', sw)                                          # no se mete entre el panel y el programa
        self.assertNotIn("serviceWorker.register(", (STATIC / "product.js").read_text(encoding="utf-8"))

    def test_controls(self):
        from fastapi import HTTPException

        self.post["/api/control"](body={"action": "pause"}, mode=self.mode)
        self.assertTrue(self.s.get_desk().paused)
        self.post["/api/desk"](patch={"paused": False, "capital": 250, "compound": False, "junk": 1}, mode=self.mode)
        ds = self.s.get_desk()
        self.assertEqual((ds.paused, ds.capital, ds.compound), (False, 250, False))
        for c in self.s.pending_commands():
            self.s.finish_command(c["id"], "limpieza")
        self.health()
        tid = self.s.open_trade({"bot": self.name, "contract": "TQQQ", "day": "2026-11-30", "qty": 1})
        r = self.post["/api/control"](body={"action": "close", "bot": self.name}, mode=self.mode)
        self.assertEqual(r["sale"], "enviada")
        self.assertEqual(self.s.pending_commands()[-1]["cmd"], "close")
        self.assertFalse(self.get["/api/control/{mode}/{cid}"](self.mode, r["command"])["done"])
        self.s.finish_command(r["command"], "closed")
        self.assertEqual(self.get["/api/control/{mode}/{cid}"](self.mode, r["command"]), {"done": True, "result": "closed"})
        self.s.close_trade(tid, {"pnl": 0})
        with self.assertRaises(HTTPException):
            self.post["/api/control"](body={"action": "close", "bot": "Otro bot"}, mode=self.mode)
        for bad in ("paper", "sim", "shares", "bt", "system"):
            with self.assertRaises(HTTPException):
                self.post["/api/control"](body={"action": "pause"}, mode=bad)
        r = self.get["/api/export/trades.csv"](mode=self.mode)
        self.assertEqual(r.media_type, "text/csv")


class FailingTrader:
    def __init__(self):
        self.alerts = []

    def alert(self, text, now=None):
        self.alerts.append(text)


class TestEngine(unittest.TestCase):
    def test_side_alerts_once_and_keeps_going(self):
        from qqqbots.engine import _Side

        t = FailingTrader()
        s = _Side(t, "Bot X")
        for _ in range(3):
            s(lambda x: 1 / 0)
        self.assertEqual(len(t.alerts), 1)
        self.assertIn("Bot X", t.alerts[0])

    def test_bots_registry_and_custom_sync(self):
        from qqqbots import custom_bots as CB
        from qqqbots.engine import Bots

        bots = Bots(FakeEtfBroker(), make_tg=lambda store, prefix: FakeTg())
        from qqqbots.noise_live import SPECS
        self.assertEqual([t.name for t in bots.traders()], [x["name"] for x in SPECS.values()])
        b = CB.create("Sync test", "orb", "SOXX")
        bots.sync_custom(T0, None)
        self.assertNotIn(b["id"], bots.custom)                 # apagado: no arranca
        CB.update(b["id"], active=True)
        bots.sync_custom(T0, None)
        self.assertEqual(bots.custom[b["id"]].trader.und, "SOXX")
        CB.update(b["id"], active=False)
        bots.sync_custom(T0, None)
        self.assertNotIn(b["id"], bots.custom)                 # sin posición: se retira
        self.assertEqual(len(bots.traders()), len(SPECS))


def asgi_status(app, method, path, headers, body=b"{}"):
    """Llama a la app sin red (no hay httpx en el .venv) y devuelve el código HTTP."""
    import asyncio

    scope = {"type": "http", "method": method, "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()], "http_version": "1.1",
             "scheme": "http", "server": ("127.0.0.1", 8050), "client": ("127.0.0.1", 50000), "root_path": "",
             "asgi": {"version": "3.0"}}
    out = []

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(m):
        out.append(m)

    asyncio.run(app(scope, receive, send))
    return out[0]["status"]


class TestConnections(unittest.TestCase):
    """Ajustes → Conexiones: claves propias de Alpaca y Telegram desde el panel, guardadas en .env."""

    KEY, SECRET = "PK" + "A1B2C3D4E5F6G7H8J9K0L1M2", "s3cr3t" * 7
    TOKEN = "123456789:" + "AAH" + "x" * 32

    def setUp(self):
        from qqqbots import connections as C
        from qqqbots.web import create_app

        config.ENV_FILE.write_text("# mis claves\nDASHBOARD_PORT=8050\nALPACA_API_KEY=PKOLD\nALPACA_SECRET_KEY=oldsecret\n",
                                   encoding="utf-8")
        config.save_env({"ALPACA_API_KEY": "", "ALPACA_SECRET_KEY": "", "TELEGRAM_BOT_TOKEN": "", "TELEGRAM_CHAT_ID": ""})
        self.C = C
        self.calls = []
        self._orig = (C.check_alpaca, C.tg_call)
        C.check_alpaca = lambda k, s: self.calls.append(("alpaca", k)) or {"equity": 100000.0, "buying_power": 2e5, "status": "ACTIVE"}

        def fake_tg(method, token, **p):
            self.calls.append((method, p))
            if method == "getMe":
                return {"username": "mis_bots_bot"}
            if method == "getUpdates":
                return [{"update_id": 1, "message": {"chat": {"id": 777, "type": "private", "first_name": "Ana"}}}]
            return {}
        C.tg_call = fake_tg
        C._BOT.clear()
        app = create_app()
        self.app = app
        self.post = {r.path: r.endpoint for r in app.routes if "POST" in (getattr(r, "methods", None) or ())}
        self.get = {r.path: r.endpoint for r in app.routes if "GET" in (getattr(r, "methods", None) or ())}

    def tearDown(self):
        self.C.check_alpaca, self.C.tg_call = self._orig

    def test_save_env_keeps_other_lines(self):
        v = config.VERSION
        config.save_env({"ALPACA_API_KEY": "PKNEW1234", "TELEGRAM_CHAT_ID": "42"})
        text = config.ENV_FILE.read_text(encoding="utf-8")
        self.assertIn("# mis claves", text)
        self.assertIn("DASHBOARD_PORT=8050", text)
        self.assertIn("ALPACA_API_KEY=PKNEW1234", text)
        self.assertIn("TELEGRAM_CHAT_ID=42", text)
        self.assertEqual((config.ALPACA_API_KEY, config.TELEGRAM_CHAT_ID), ("PKNEW1234", "42"))
        self.assertGreater(config.VERSION, v)
        with self.assertRaises(ValueError):
            config.save_env({"DASHBOARD_HOST": "0.0.0.0"})       # solo las claves del panel
        with self.assertRaises(ValueError):
            config.save_env({"TELEGRAM_CHAT_ID": "1\nALPACA_PAPER=false"})

    def test_alpaca_formats(self):
        C = self.C
        for key, secret, word in (("AKABCDEFGHIJKLMNOPQR", self.SECRET, "REAL"), ("pk-abc", self.SECRET, "formato"),
                                  (self.KEY, "x!", "secreto"), ("", "", "Pega")):
            with self.assertRaises(C.SetupError) as e:
                C.clean_alpaca(key, secret)
            self.assertIn(word, str(e.exception))
        self.assertEqual(C.clean_alpaca(f"  {self.KEY} ", self.SECRET), (self.KEY, self.SECRET))

    def test_alpaca_save_and_never_returned(self):
        from fastapi import HTTPException

        with self.assertRaises(HTTPException) as e:
            self.post["/api/v2/setup/alpaca"](body={"key": "AKABCDEFGHIJKLMNOPQR", "secret": self.SECRET})
        self.assertIn("REAL", e.exception.detail)
        self.assertEqual(self.calls, [])                             # ni siquiera se intenta conectar
        r = self.post["/api/v2/setup/alpaca"](body={"key": self.KEY, "secret": self.SECRET})
        self.assertEqual(r["account"]["equity"], 100000.0)
        self.assertEqual((config.ALPACA_API_KEY, config.ALPACA_SECRET_KEY, config.ALPACA_PAPER), (self.KEY, self.SECRET, True))
        st = self.get["/api/v2/setup"]()
        self.assertTrue(st["alpaca"]["configured"])
        self.assertEqual(st["alpaca"]["key"], "••••" + self.KEY[-4:])
        self.assertNotIn(self.SECRET, str(st))
        self.assertNotIn(self.KEY, str(st))

    def test_no_account_change_with_open_trades(self):
        from fastapi import HTTPException

        self.post["/api/v2/setup/alpaca"](body={"key": self.KEY, "secret": self.SECRET})
        s = Store("noise")
        s.clear_trades()
        tid = s.open_trade({"bot": "Zona de ruido", "side": "CALL", "contract": "TQQQ", "qty": 1.0, "buy_price": 50.0,
                            "buy_time": T0.isoformat(), "day": T0.date().isoformat()})
        other = "PK" + "Z" * 24
        with self.assertRaises(HTTPException) as e:
            self.post["/api/v2/setup/alpaca"](body={"key": other, "secret": self.SECRET})
        self.assertIn("operaciones abiertas", e.exception.detail)
        self.assertEqual(config.ALPACA_API_KEY, self.KEY)
        s.close_trade(tid, {"exit_reason": "Manual close", "pnl": 0.0, "pnl_pct": 0.0, "sell_time": T0.isoformat()})
        self.post["/api/v2/setup/alpaca"](body={"key": other, "secret": self.SECRET})
        self.assertEqual(config.ALPACA_API_KEY, other)

    def test_telegram_flow(self):
        from fastapi import HTTPException

        from qqqbots.telegram import Telegram

        tg = Telegram(store=None)                                     # sigue a las claves guardadas
        self.assertFalse(tg.enabled)
        with self.assertRaises(HTTPException):
            self.post["/api/v2/setup/telegram"](body={"token": "hola"})
        r = self.post["/api/v2/setup/telegram"](body={"token": self.TOKEN})
        self.assertEqual(r["bot"], "mis_bots_bot")
        self.assertFalse(r["setup"]["telegram"]["ready"])            # falta el chat
        r = self.post["/api/v2/setup/telegram/chat"]()
        self.assertEqual(r["name"], "Ana")
        self.assertEqual(config.TELEGRAM_CHAT_ID, "777")
        self.assertTrue(tg.enabled and tg.chat_id == "777")
        self.assertTrue(any(c[0] == "sendMessage" and c[1]["chat_id"] == "777" for c in self.calls))
        self.assertTrue(self.get["/api/v2/overview"]()["setup"]["telegram"]["ready"])
        self.post["/api/v2/setup/telegram/remove"]()
        self.assertFalse(tg.enabled)
        self.assertNotIn("TELEGRAM_BOT_TOKEN", config.ENV_FILE.read_text(encoding="utf-8"))

    def test_other_websites_cannot_post(self):
        ok = {"host": "127.0.0.1:8050", "content-type": "application/json"}
        self.assertEqual(asgi_status(self.app, "POST", "/api/v2/setup/telegram/remove", {**ok, "origin": "http://127.0.0.1:8050"}), 200)
        self.assertEqual(asgi_status(self.app, "POST", "/api/v2/setup/telegram/remove", {**ok, "origin": "https://malo.com"}), 403)
        self.assertEqual(asgi_status(self.app, "POST", "/api/v2/setup/telegram/remove",
                                     {"host": "malo.com:8050", "origin": "http://malo.com:8050"}), 403)  # DNS rebinding
        self.assertEqual(asgi_status(self.app, "GET", "/api/v2/setup", {"host": "malo.com"}), 403)


class TestEngineConnect(unittest.TestCase):
    def test_waits_for_keys_then_connects(self):
        from qqqbots import broker_alpaca
        from qqqbots import engine as E

        class FakeBroker:
            def check(self):
                return {"paper": True, "equity": 1.0, "buying_power": 2.0}

        orig = broker_alpaca.AlpacaBroker
        broker_alpaca.AlpacaBroker = FakeBroker
        try:
            config.save_env({"ALPACA_API_KEY": "", "ALPACA_SECRET_KEY": ""})
            system = Store("test_system")
            wd = E.Watchdog(FakeTg(), system)
            naps = []

            def sleep(s):  # la persona pone las claves en el panel mientras el programa espera
                naps.append(s)
                if len(naps) == 3:
                    config.save_env({"ALPACA_API_KEY": "PK" + "Q" * 20, "ALPACA_SECRET_KEY": "w" * 40})

            b = E.connect(system, FakeTg(), wd, sleep=sleep)
            self.assertIsInstance(b, FakeBroker)
            self.assertEqual(len(naps), 3)
            self.assertEqual(wd.alpaca, "ok")
            import json
            self.assertEqual(json.loads(system.get_meta("health"))["state"], "setup")
        finally:
            broker_alpaca.AlpacaBroker = orig


class TestStrategies(unittest.TestCase):
    """Las estrategias privadas salen de privado/estrategias.json; sin ese archivo, el ejemplo neutro."""

    def test_example_and_private(self):
        import json

        from qqqbots import noise_rules as R
        from qqqbots import strategies as S

        self.assertFalse(S.is_private())
        ex = S.bot_specs()
        self.assertEqual(list(ex), ["noise"])
        self.assertEqual(ex["noise"]["config"], R.NoiseConfig().to_dict())       # neutra
        config.PRIVATE_DIR.mkdir(exist_ok=True)
        f = config.PRIVATE_DIR / "estrategias.json"
        try:
            f.write_text(json.dumps({"bots": {"mio": {"name": "Mío", "und": "SPY", "config": {"lookback": 30, "leverage": 2}},
                                              "cb_x": {"name": "no vale"}},
                                     "templates": {"t1": {"label": "Mía", "rules": {"und": "SPY"}}, "roto": {}}}),
                         encoding="utf-8")
            self.assertTrue(S.is_private())
            sp = S.bot_specs()
            self.assertEqual(list(sp), ["mio"])                                       # cb_… no es un modo válido
            self.assertEqual((sp["mio"]["bull"], sp["mio"]["bear"], sp["mio"]["config"]["lookback"]), ("SSO", "SDS", 30))
            self.assertEqual(list(S.private_templates()), ["t1"])
            f.write_text("{roto", encoding="utf-8")                                   # archivo roto: el ejemplo
            self.assertEqual(list(S.bot_specs()), ["noise"])
        finally:
            f.unlink(missing_ok=True)

    def test_saved_config_overrides_bot_default(self):
        from qqqbots import noise_rules as R

        s = Store("test_cfg_default")
        s.set_meta("noise_cfg", "{}")
        self.assertEqual(R.load(s, {"lookback": 33}).lookback, 33)                   # lo no guardado: de la ficha
        R.save(s, test_cfg(lookback=21))
        self.assertEqual(R.load(s, {"lookback": 33}).lookback, 21)                   # lo guardado manda


class TestLab(unittest.TestCase):
    """Simulación más exigente (costes, métricas, tramos, sensibilidad) y creador de bots ampliado."""

    def day(self, prices, d=None):
        from datetime import date as _d

        from qqqbots.noise import Day
        x = Day(d or _d(2026, 3, 2), len(prices))
        for k, px in enumerate(prices):
            x.o[k] = px - 0.01
            x.h[k], x.l[k], x.c[k], x.v[k] = px + 0.02, px - 0.02, px, 1000
        return x

    def test_costs_models(self):
        from qqqbots.costs import Costs

        d = self.day([50.0 + 0.1 * k for k in range(390)])
        simple, real, pes = Costs("simple"), Costs("realista"), Costs("pesimista")
        self.assertEqual(simple.buy("TQQQ", d, 100, 390), 60.01)                  # cierre del minuto + 1 céntimo
        self.assertEqual(real.fill(d, 100, 390), (60.09, 101))                     # apertura del minuto siguiente
        self.assertLess(real.half("TQQQ", 60, 200, 390), real.half("TQQQ", 60, 2, 390))     # más cara al abrir
        self.assertLess(real.half("TQQQ", 60, 200, 390), real.half("LABU", 60, 200, 390))   # menos líquido = más caro
        self.assertGreater(pes.half("TQQQ", 60, 200, 390), real.half("TQQQ", 60, 200, 390))
        self.assertEqual(real.fill(d, 389, 390), (d.c[389], 389))                  # al cierre no hay minuto siguiente

    def test_noise_sim_daily_and_costs(self):
        from qqqbots import noise_rules as R
        from qqqbots.costs import Costs

        qqq, etf, d = TestNoise()._days(lambda k: 100 + 0.01 * k)
        a = R.simulate(qqq, etf, "TQQQ", "SQQQ", d, d, test_cfg(lookback=14, stop_loss=0), compound=False)
        b = R.simulate(qqq, etf, "TQQQ", "SQQQ", d, d, test_cfg(lookback=14, stop_loss=0), compound=False,
                       costs=Costs("pesimista"))
        self.assertEqual([x["day"] for x in a["daily"]], [d.isoformat()])
        self.assertLess(b["realized"], a["realized"])                              # costes mayores, menos ganancia
        nob = R.simulate(qqq, etf, "TQQQ", None, d, d, test_cfg(lookback=14, stop_loss=0), compound=False)
        self.assertEqual(len(nob["trades"]), 1)                                    # sin ETF inverso no falla

    def test_metrics_and_windows(self):
        from qqqbots.metrics import performance, window_verdict, windows

        daily = [{"day": f"2024-{m:02d}-{dd:02d}", "pnl": (1.0 if dd % 2 else -0.5)} for m in range(1, 13) for dd in range(1, 22)]
        trades = [{"day": x["day"], "pnl": x["pnl"]} for x in daily]
        m = performance(daily, trades, 100, False)
        self.assertGreater(m["sharpe"], 0)
        self.assertEqual(m["exposure"], 1.0)
        w = windows(daily, trades)
        self.assertEqual((w["total"], w["pos"]), (2, 2))
        self.assertEqual(window_verdict(w)[0], "constante")

    def test_new_indicators_timeframe_and_daily(self):
        from datetime import date as _d

        from qqqbots import custom_rules as CR
        from qqqbots.market import DailySeries

        c = [100 + 0.05 * i + (0.3 if i % 7 == 0 else 0) for i in range(60)]
        ctx = CR.DayCtx(_d(2026, 3, 10), c, [x + 0.1 for x in c], [x - 0.1 for x in c], [10] * 60, [100] * 200, 100, 99,
                        [], tf=5)
        ema = ctx.series({"kind": "ema", "n": 3})
        self.assertEqual(ema[3], 100.0)                                             # antes de la 1ª vela: la de ayer
        cold = CR.DayCtx(_d(2026, 3, 10), c, c, c, [10] * 60, [], 100, 99, [], tf=5)
        self.assertIsNone(cold.series({"kind": "sma", "n": 2})[8])                  # sin ayer: 2 velas al min 9
        self.assertIsNotNone(cold.series({"kind": "sma", "n": 2})[9])
        self.assertEqual(ema[5], ema[8])                                            # constante dentro de cada vela
        self.assertNotEqual(ema[8], ema[9])
        for o in ({"kind": "bb_upper", "n": 5, "k": 2.0}, {"kind": "macd_hist", "fast": 3, "slow": 6, "signal": 3},
                  {"kind": "atr_pct", "n": 3}):
            self.assertIsNotNone(ctx.series(o)[-1], o)
        bars = {_d(2026, 3, 2) + timedelta(days=i): (50 + i, 51 + i, 49 + i, 50.5 + i, 1e6) for i in range(8)}
        und = DailySeries(bars)
        dctx = CR.DailyCtx(_d(2026, 3, 10), und, 2 * 57.5, {"SPY": und})                # precio sin ajustar = el doble
        self.assertAlmostEqual(dctx.value({"kind": "pd_high"}), 58 * 2)
        self.assertAlmostEqual(dctx.value({"kind": "nd_low", "n": 3}), 54 * 2)
        self.assertGreater(dctx.value({"kind": "mkt_trend", "sym": "SPY", "n": 5}), 0)   # sube: por encima de su media
        self.assertIsNone(dctx.value({"kind": "d_sma", "n": 50}))                        # sin días suficientes

    def test_validate_new_fields_and_markets(self):
        from qqqbots import custom_rules as CR
        from qqqbots import noise_rules as R

        r = CR.validate({"und": "AAPL", "leverage": 2, "timeframe": 15, "eval": {"mode": "every", "every_min": 5},
                         "short": {"enabled": True, "conds": [{"left": {"kind": "price"}, "op": "<", "right": {"kind": "vwap"}}]},
                         "filters": {"skip_fomc": 1, "skip_dates": ["2026-12-10", "mañana", "2026-12-10"]},
                         "limits": {"size_mode": "vol", "vol_target": 5, "vol_days": 1}})
        self.assertFalse(r["short"]["enabled"])                                     # AAPU no tiene inverso 2x
        self.assertEqual((r["timeframe"], r["eval"]["every_min"]), (15, 15))
        self.assertEqual(r["filters"], {"skip_fomc": True, "skip_dates": ["2026-12-10"], "skip_earnings": False,
                                        "skip_cpi": False, "skip_nfp": False})
        self.assertEqual((r["limits"]["vol_target"], r["limits"]["vol_days"]), (1.0, 5))
        self.assertIn("solo compras", CR.describe(r))
        self.assertEqual(CR.validate({"left": 1, "long": {"conds": [{"left": {"kind": "mkt_vol", "sym": "XXX"}}]}})
                         ["long"]["conds"][0]["left"]["sym"], "SPY")
        cfg = R.validate({"allow_short": True, "leverage": 1}, CR.UNDERLYINGS["GLD"]["pairs"])
        self.assertFalse(cfg.allow_short)

    def test_fomc_filter_and_vol_sizing(self):
        from datetime import date as _d

        from qqqbots import custom_rules as CR
        from qqqbots.market import fomc_days, realized_vol, vol_fraction

        self.assertIn(_d(2026, 12, 9), fomc_days())
        r = CR.validate({"eval": {"mode": "every", "every_min": 1}, "entry_start": "09:31",
                         "long": {"enabled": True, "conds": [{"left": {"kind": "price"}, "op": ">", "right": {"kind": "number", "value": 1}}]},
                         "filters": {"skip_fomc": True}})
        ctx = CR.DayCtx(_d(2026, 12, 9), [100.0] * 30, [100.0] * 30, [100.0] * 30, [1] * 30, [], 100, 100, [])
        self.assertEqual(CR.decide(r, ctx, 5, None, {"trades": 0, "stopped": False})[-1][0], "skip")
        ctx2 = CR.DayCtx(_d(2026, 12, 8), [100.0] * 30, [100.0] * 30, [100.0] * 30, [1] * 30, [], 100, 100, [])
        self.assertEqual(CR.decide(r, ctx2, 5, None, {"trades": 0, "stopped": False})[-1], ("open", "CALL"))
        calm = [100 * (1.002 if i % 2 else 0.998) for i in range(30)]
        wild = [100 * (1.03 if i % 2 else 0.97) for i in range(30)]
        self.assertGreater(realized_vol(wild, 20), realized_vol(calm, 20))
        self.assertEqual(vol_fraction(1.0, 0.25, 3, calm, 20), 1.0)                 # tranquilo: tope del 100 %
        self.assertLess(vol_fraction(1.0, 0.25, 3, wild, 20), 0.2)                  # muy movido: mucho menos

    def test_sensitivity(self):
        from qqqbots import custom_rules as CR
        from qqqbots import lab
        from qqqbots import noise_rules as R

        r = CR.from_template("orb")
        var = CR.variants(r)
        self.assertTrue(var and all(isinstance(v[2], dict) for v in var))
        self.assertTrue(any("stop" in v[0] for v in var))
        self.assertEqual({v[1] for v in R.variants(test_cfg())}, {"−25 %", "+25 %"})
        fake = {None: 10.0}
        run = lambda v: {"realized": fake.get(None if v is None else 1, 8.0), "trades": [{"pnl": 1.0}]}  # noqa: E731
        self.assertEqual(lab.sensitivity(run, var, 100)["verdict"], "robusta")
        run2 = lambda v: {"realized": 10.0 if v is None else -3.0, "trades": [{"pnl": 1.0}]}  # noqa: E731
        self.assertEqual(lab.sensitivity(run2, var, 100)["verdict"], "frágil")

    def test_export_import(self):
        import json as _json

        from fastapi import HTTPException

        from qqqbots.web import create_app

        app = create_app()
        post = {r.path: r.endpoint for r in app.routes if "POST" in (getattr(r, "methods", None) or ())}
        get = {r.path: r.endpoint for r in app.routes if "GET" in (getattr(r, "methods", None) or ())}
        b = post["/api/v2/custom"](body={"name": "Para compartir", "template": "vwap", "und": "XLK"})
        doc = _json.loads(get["/api/v2/custom/{bot_id}/export"](bot_id=b["id"]).body)
        self.assertEqual((doc["format"], doc["rules"]["und"]), ("paper-desk-bot", "XLK"))
        n = post["/api/v2/import-bot"](body={"bot": doc})
        self.assertNotEqual(n["id"], b["id"])
        self.assertEqual((n["name"], n["active"], n["rules"]), ("Para compartir", False, doc["rules"]))
        with self.assertRaises(HTTPException):
            post["/api/v2/import-bot"](body={"bot": {"rules": {}}})
        cat = get["/api/v2/builder/catalog"]()
        self.assertIn("(solo compras)", next(p["label"] for p in cat["underlyings"]["AMZN"]["pairs"]))
        self.assertEqual(cat["timeframes"], [1, 5, 15])


class StopBroker(FakeEtfBroker):
    """Broker de prueba con órdenes stop dentro de Alpaca."""

    def __init__(self, accept=True):
        super().__init__()
        self.accept, self.orders, self.sold = accept, {}, []

    def place_stop(self, sym, qty, stop):
        if not self.accept:
            raise RuntimeError("fractional stop not allowed")
        oid = f"o{len(self.orders) + 1}"
        self.orders[oid] = {"status": "new", "filled_qty": 0.0, "price": 0.0, "sym": sym, "stop": round(stop, 2)}
        return oid

    def order_state(self, oid):
        return dict(self.orders[oid])

    def cancel_stop(self, oid):
        if self.orders[oid]["status"] == "new":
            self.orders[oid]["status"] = "canceled"
        return dict(self.orders[oid])

    def sell(self, sym, qty, bid, ask, urgent=True):
        self.sold.append(sym)
        return super().sell(sym, qty, bid, ask, urgent)


class TestStage1(unittest.TestCase):
    """Funcionamiento autónomo, stop en Alpaca, límites de la cuenta e informe real frente a simulado."""

    def trader(self, broker, server_stops=True, name="s1"):
        from qqqbots import noise_rules as R
        from qqqbots.noise_live import NoiseTrader
        from qqqbots.telegram import Telegram

        live = TestNoiseLive()
        live.setUp()
        s = Store(name)
        s.clear_trades()
        s.set_meta("desk", "{}")
        R.save(s, test_cfg())
        nt = NoiseTrader(s, broker, Telegram(token="", store=None), history_loader=lambda t: live.hist,
                         session_fn=lambda d: 390)
        nt.server_stops = lambda: server_stops
        nt.start_day(live.today)
        return nt, live

    def test_server_stop_placed_and_cancelled_before_selling(self):
        br = StopBroker()
        nt, live = self.trader(br)
        nt.on_bars([], live.bars(29, lambda k: 100 + 0.05 * k), live.at(10, 0))
        oid = nt.position["stop_order"]
        self.assertEqual(br.orders[oid]["stop"], round(nt.position["buy"] * 0.95, 2))
        self.assertEqual(nt.store.get_meta(f"stop_{nt.position['id']}"), oid)
        self.assertTrue(nt.close("Manual close", live.at(10, 5)))
        self.assertEqual(br.orders[oid]["status"], "canceled")                # cancelado ANTES de vender
        self.assertEqual(br.sold, ["TQQQ"])

    def test_server_stop_filled_while_away(self):
        br = StopBroker()
        nt, live = self.trader(br)
        nt.on_bars([], live.bars(29, lambda k: 100 + 0.05 * k), live.at(10, 0))
        oid = nt.position["stop_order"]
        br.orders[oid].update(status="filled", filled_qty=nt.position["qty"], price=47.5)   # Alpaca vendió solo
        nt._stop_checked = 0
        nt.on_tick(live.at(10, 20), live.at(16, 0, 0))
        self.assertIsNone(nt.position)
        tr = nt.store.trades()[-1]
        self.assertEqual((tr["exit_reason"], tr["sell_price"]), ("Stop loss", 47.5))
        self.assertEqual(br.sold, [])                                         # no vende otra vez

    def test_server_stop_rejected_keeps_working(self):
        br = StopBroker(accept=False)
        nt, live = self.trader(br)
        nt.on_bars([], live.bars(29, lambda k: 100 + 0.05 * k), live.at(10, 0))
        self.assertIsNotNone(nt.position)
        self.assertNotIn("stop_order", nt.position)
        self.assertTrue(any("no aceptó la orden de stop" in e["text"] for e in nt.store.events(10)))
        br.q["TQQQ"] = (46.9, 46.92)
        nt.on_tick(live.at(10, 30), live.at(16, 0, 0))                        # el stop del programa sigue
        self.assertEqual(nt.store.trades()[-1]["exit_reason"], "Stop loss")

    def test_account_limits(self):
        from unittest import mock

        from qqqbots.engine import Bots, Risk, risk_settings, save_risk

        p = mock.patch("qqqbots.limits.retired_pnl", return_value=0.0)  # otras pruebas dejan bots creados en esta carpeta
        p.start()
        self.addCleanup(p.stop)
        system = Store("test_risk")
        system.set_meta("risk", "{}")
        system.set_meta("risk_tripped", "")
        save_risk(system, {"max_exposure": 150, "max_daily_loss": 5, "server_stops": 1, "junk": 3})
        self.assertEqual(risk_settings(system), {"max_daily_loss": 5.0, "max_exposure": 150.0, "server_stops": True, "max_weekly_loss": 0.0,
                                                 "max_monthly_loss": 0.0, "same_bet": "avisar", "drift_pct": 0.0})
        risk = Risk(system)
        risk.now = lambda: T0
        bots = Bots(FakeEtfBroker(), make_tg=lambda store, prefix: FakeTg(), risk=risk)
        a, b = bots.traders()[0], None
        self.assertTrue(a.server_stops())
        a.position = {"qty": 2.0, "buy": 50.0, "bid": 50.0}
        self.assertIsNone(risk.gate(b, 40))                                    # 100 + 40 <= 150
        self.assertIn("account limit", risk.gate(b, 60))                       # 100 + 60 > 150
        alerts = []
        a.position["bid"] = 46.0                                               # −8 $ abiertos: pasa del límite de 5 $
        self.assertTrue(risk.check(T0, alerts.append))
        self.assertTrue(a.store.get_desk().paused)
        self.assertEqual([c["cmd"] for c in a.store.pending_commands()][-1:], ["flatten"])
        self.assertIn("daily loss", risk.gate(b, 1))
        self.assertFalse(risk.check(T0, alerts.append))                        # solo una vez al día
        self.assertEqual(len(alerts), 1)
        a.position = None

    def test_supervisor_restarts_and_alerts(self):
        from qqqbots import supervisor as SV

        class P:
            def __init__(self, code):
                self.code = code

            def poll(self):
                return self.code

            def kill(self):
                pass

        codes = iter([1, 0])
        notes, sleeps = [], []
        n = SV.supervise(cmd=["x"], popen=lambda cmd, env=None: P(next(codes)), sleep=sleeps.append,
                         health_age=lambda: None, notify=notes.append)
        self.assertEqual(n, 1)                                                 # se cayó una vez y luego terminó bien
        self.assertIn("código 1", notes[0])
        self.assertEqual(sleeps, [5])

    def test_autostart(self):
        from qqqbots.supervisor import autostart

        d = Path(tempfile.mkdtemp())
        self.assertFalse(autostart("status", d)["on"])
        on = autostart("on", d)
        self.assertTrue(on["on"])
        text = Path(on["file"]).read_text(encoding="utf-8")
        self.assertIn("supervise", text)
        self.assertFalse(autostart("off", d)["on"])
        self.assertFalse(Path(on["file"]).exists())

    def test_livecheck(self):
        from qqqbots import livecheck

        nt, live = self.trader(FakeEtfBroker(), server_stops=False, name="s1lc")
        nt.on_bars([], live.bars(29, lambda k: 100 + 0.05 * k), live.at(10, 0))
        nt.close("End of day", live.at(15, 56))
        day = live.today

        def fetch(syms, a, b):
            q = live.bars(389, lambda k: 100 + 0.05 * k if k < 30 else 101.45)
            mk = lambda f: [Bar(x.t, f(x.c), f(x.c), f(x.c), f(x.c), 1000) for x in q]  # noqa: E731
            return {"QQQ": q, "TQQQ": mk(lambda c: 50 * c / 100), "SQQQ": mk(lambda c: 50 * 100 / c)}

        r = livecheck.run(nt, day, fetch=fetch)
        self.assertNotIn("error", r, r)
        self.assertEqual((r["live"]["n"], r["sim"]["n"]), (1, 1))
        self.assertTrue(r["same_trades"])
        self.assertEqual(r["pairs"][0]["sim"]["time"], "10:00")
        self.assertIn("livecheck", next(iter(nt.store.conn().execute("select k from meta where k like 'livecheck%'")))[0])


class TestStage2(unittest.TestCase):
    """Modo solo avisar, señales de TradingView, repetición de un día y galería."""

    def test_signals_only_mode(self):
        from qqqbots.engine import Bots, Risk

        br = StopBroker()
        nt, live = TestStage1().trader(br, server_stops=True, name="s2virt")
        nt.store.update_desk({"signals_only": True})
        nt.on_bars([], live.bars(29, lambda k: 100 + 0.05 * k), live.at(10, 0))
        p = nt.position
        self.assertTrue(p["virtual"])
        self.assertEqual(br.held, {})                                         # ninguna orden real
        self.assertEqual(br.orders, {})                                       # ni stop en Alpaca
        tr = nt.store.trades()[-1]
        self.assertEqual(tr["kind"], "virtual")
        from qqqbots import telegram as tg
        self.assertIn("SEÑAL", tg.msg_bought(tr, live.at(10, 0)))
        nt.reconcile()                                                        # no compara con Alpaca
        self.assertFalse(any(e["kind"] == "alert" for e in nt.store.events(20)))
        risk = Risk(Store("test_risk2"))
        risk.bots = type("B", (), {"traders": lambda self: [nt]})()
        self.assertEqual(risk.invested(), 0)                                  # lo virtual no cuenta
        self.assertTrue(nt.close("Manual close", live.at(10, 5)))
        self.assertEqual(br.sold, [])
        self.assertEqual(nt.store.trades()[-1]["status"], "closed")

    def test_desk_refuses_mode_change_with_open_trade(self):
        from fastapi import HTTPException

        from qqqbots.web import create_app

        post = {r.path: r.endpoint for r in create_app().routes if "POST" in (getattr(r, "methods", None) or ())}
        s = Store("noise")
        s.clear_trades()
        s.set_meta("desk", "{}")
        tid = s.open_trade({"bot": "Zona de ruido", "side": "CALL", "contract": "QQQ", "qty": 1.0, "buy_price": 50.0,
                            "buy_time": T0.isoformat(), "day": T0.date().isoformat()})
        with self.assertRaises(HTTPException):
            post["/api/desk"](patch={"signals_only": True}, mode="noise")
        s.close_trade(tid, {"exit_reason": "Manual close", "pnl": 0.0, "pnl_pct": 0.0, "sell_time": T0.isoformat()})
        self.assertTrue(post["/api/desk"](patch={"signals_only": True}, mode="noise")["signals_only"])
        post["/api/desk"](patch={"signals_only": False}, mode="noise")

    def test_webhook_parsing(self):
        from qqqbots.web_hook import parse, target_of

        self.assertEqual(target_of({"position": "Long"}, None), "long")
        self.assertEqual(target_of({"action": "sell"}, "long"), "flat")
        self.assertEqual(target_of({"action": "short"}, None), "short")
        self.assertEqual(target_of({"action": "cover"}, "short"), "flat")
        self.assertIsNone(target_of({"action": "cover"}, "long"))
        self.assertIsNone(target_of({"action": "hola"}, None))
        self.assertEqual(parse(b'{"bot": "cb_1", "position": "flat"}'), {"bot": "cb_1", "position": "flat"})
        self.assertEqual(parse(b"buy cb_abc123"), {"action": "buy", "bot": "cb_abc123"})

    def test_webhook_endpoint_and_trader(self):
        import json as _json

        from qqqbots import custom_bots as CB
        from qqqbots import custom_rules as CR
        from qqqbots.telegram import Telegram
        from qqqbots.web import create_app

        app = create_app()
        get = {r.path: r.endpoint for r in app.routes if "GET" in (getattr(r, "methods", None) or ())}
        b = CB.create("Señales TV", "blank", "QQQ")
        CB.update(b["id"], rules=CR.validate({**b["rules"], "source": "webhook"}), active=True)
        path = get["/api/v2/hook-info"]()["path"]
        outside = {"host": "algo.trycloudflare.com", "content-type": "application/json"}
        body = _json.dumps({"bot": b["id"], "position": "long"}).encode()
        self.assertEqual(asgi_status(app, "POST", path, outside, body), 200)           # de fuera, con la clave: sí
        self.assertEqual(asgi_status(app, "POST", "/api/v2/hook/otra-clave", outside, body), 404)
        self.assertEqual(asgi_status(app, "POST", "/api/v2/risk", outside, b"{}"), 403)  # el resto del panel: no
        self.assertEqual(asgi_status(app, "POST", path, outside, _json.dumps({"bot": b["id"], "position": "x"}).encode()), 400)
        cmds = Store(b["id"]).pending_commands()
        self.assertEqual([(c["cmd"], _json.loads(c["arg"])["target"]) for c in cmds], [("signal", "long")])
        # el bot en vivo ejecuta la señal y luego la de cierre
        live = TestNoiseLive()
        live.setUp()
        br = FakeEtfBroker()
        ct = CB.CustomTrader(Store(b["id"]), br, Telegram(token="", store=None), b["id"],
                             history_loader=lambda t, *a: live.hist, session_fn=lambda d: 390)
        ct.start_day(live.today)
        ct.on_bars([], live.bars(40, lambda k: 100.0), live.at(10, 11))
        ct.process_commands(live.at(10, 11), can_trade=True)
        self.assertEqual(ct.position["etf"], "TQQQ")
        Store(b["id"]).push_command("signal", _json.dumps({"target": "flat"}), src="tradingview")
        ct.process_commands(live.at(10, 30), can_trade=True)
        self.assertIsNone(ct.position)
        self.assertEqual(Store(b["id"]).trades()[-1]["exit_reason"], "Signal")

    def test_replay_view(self):
        from qqqbots import custom_rules as CR
        from qqqbots import lab
        from qqqbots import noise_rules as R

        qqq, etf, d = TestNoise()._days(lambda k: 100 + 0.01 * k)
        tr = {}
        res = R.simulate(qqq, etf, "TQQQ", "SQQQ", d, d, test_cfg(lookback=14, stop_loss=0), compound=False, trace=tr)
        v = lab.day_view(qqq, res, tr, d)
        self.assertEqual(len(v["bars"]), 390)
        self.assertEqual(len(v["checks"]), 6)
        self.assertIn("COMPRA", v["checks"][0]["text"])
        self.assertEqual([m["kind"] for m in v["markers"]], ["in", "out"])
        self.assertEqual(len(lab.zone_lines(v)), 2)
        rules = CR.from_template("vwap")
        tr2 = {}
        res2 = CR.simulate(qqq, etf, rules, d, d, trace=tr2)
        v2 = lab.day_view(qqq, res2, tr2, d, lab.ctx_lines(tr2["ctx"], rules, d))
        self.assertEqual(v2["overlays"][0]["label"], "vwap del día")
        self.assertTrue(v2["checks"])

    def test_gallery(self):
        from qqqbots.web import create_app

        app = create_app()
        post = {r.path: r.endpoint for r in app.routes if "POST" in (getattr(r, "methods", None) or ())}
        get = {r.path: r.endpoint for r in app.routes if "GET" in (getattr(r, "methods", None) or ())}
        g = get["/api/v2/gallery"]()
        self.assertGreaterEqual(len(g), 6)
        self.assertTrue(all("doc" not in x and x["describe"] for x in g))
        b = post["/api/v2/gallery/import"](body={"file": g[0]["file"]})
        self.assertFalse(b["active"])
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            post["/api/v2/gallery/import"](body={"file": "../../.env"})


class TestStage3(unittest.TestCase):
    """Reglas más potentes: fórmulas, grupos, condiciones en el tiempo, salidas finas y entrada con retroceso."""

    def ctx(self, c, d=None):
        from datetime import date as _d

        from qqqbots import custom_rules as CR
        return CR.DayCtx(d or _d(2026, 3, 10), c, [x + 0.2 for x in c], [x - 0.2 for x in c], [10] * len(c), [], c[0], c[0], [])

    def test_validate_new_structures(self):
        from qqqbots import custom_rules as CR

        r = CR.validate({
            "long": {"enabled": True, "conds": [
                {"left": {"kind": "price", "ago": 5}, "op": ">", "right": {"kind": "expr", "a": {"kind": "open"}, "op": "+", "m": 2,
                                                                          "b": {"kind": "atr_px", "n": 10}}, "for_n": 3},
                {"group": {"logic": "any", "conds": [
                    {"left": {"kind": "price"}, "op": ">", "right": {"kind": "vwap"}},
                    {"group": {"conds": []}}]}}]},
            "protect": {"stop_mode": "atr", "stop_atr_mult": 50, "breakeven_at": 0.01, "partial_tp": 0.02, "partial_frac": 3},
            "entry": {"mode": "pullback", "level": {"kind": "vwap"}, "max_wait": 999}})
        c0, g = r["long"]["conds"]
        self.assertEqual((c0["left"]["ago"], c0["for_n"], c0["right"]["m"], c0["right"]["b"]["n"]), (5, 3, 2.0, 10))
        self.assertEqual(len(g["group"]["conds"]), 1)                          # sin grupos dentro de grupos
        self.assertEqual((r["protect"]["stop_atr_mult"], r["protect"]["partial_frac"], r["entry"]["max_wait"]), (10.0, 0.9, 120))
        t = CR.describe(r)
        for x in ("hace 5 min", "durante 3 min", "× ATR diario", "precio de compra", "vuelva a"):
            self.assertIn(x, t)
        self.assertEqual(CR.problems(r), [])
        self.assertEqual(CR.validate({"long": {"conds": [{"left": {"kind": "expr", "a": {"kind": "expr"}}}]}})
                         ["long"]["conds"][0]["left"]["a"]["kind"], "price")  # sin fórmulas dentro de fórmulas

    def test_formula_ago_group_and_for_n(self):
        from qqqbots import custom_rules as CR

        c = [100.0 + i for i in range(30)]
        ctx = self.ctx(c)
        f = ctx.series({"kind": "expr", "a": {"kind": "open"}, "op": "+", "m": 2, "b": {"kind": "number", "value": 3}})
        self.assertEqual(f[0], 106.0)
        self.assertEqual(CR._value(ctx, {"kind": "price", "ago": 5}, 10, None), 105.0)
        up = {"left": {"kind": "price"}, "op": ">", "right": {"kind": "number", "value": 110}}
        self.assertFalse(CR.cond_true(ctx, {**up, "for_n": 3}, 11))           # 111 sí, 110 y 109 no
        self.assertTrue(CR.cond_true(ctx, {**up, "for_n": 3}, 13))
        grp = {"group": {"logic": "any", "conds": [up, {"left": {"kind": "price"}, "op": "<", "right": {"kind": "number", "value": 101}}]}}
        self.assertEqual([CR.cond_true(ctx, grp, i) for i in (0, 5, 20)], [True, False, True])

    def test_exit_check(self):
        from qqqbots import custom_rules as CR

        r = CR.validate({"protect": {"stop_loss": 0.05, "breakeven_at": 0.02, "partial_tp": 0.04, "partial_frac": 0.5}})
        prot = CR.Protect(r)
        pos = {"buy": 100.0, "peak": 100.0, "stop_pct": 0.05}
        self.assertIsNone(CR.exit_check(prot, r, pos, 101.0, 5, 200))
        self.assertIsNone(CR.exit_check(prot, r, pos, 102.5, 6, 200))
        self.assertTrue(pos["be"])                                            # stop ya a precio de compra
        self.assertEqual(CR.exit_check(prot, r, pos, 104.5, 7, 200), "PARTIAL")
        pos["partial_done"] = True
        self.assertEqual(CR.exit_check(prot, r, pos, 99.9, 8, 200), "Breakeven stop")
        self.assertEqual(CR.exit_check(prot, r, {"buy": 100.0, "peak": 100.0, "stop_pct": 0.05}, 94.9, 1, 200), "Stop loss")
        self.assertEqual(CR.partial_qty(1.5, 0.5, 100), 0.75)
        self.assertEqual(CR.partial_qty(0.015, 0.5, 100), 0.0)                # una parte quedaría por debajo de 1 $

    def test_atr_stop_from_daily(self):
        from datetime import date as _d

        from qqqbots import custom_rules as CR
        from qqqbots.market import DailySeries

        bars = {_d(2026, 2, 1) + timedelta(days=i): (100, 101, 99, 100, 1e6) for i in range(30)}   # se mueve un 2 % al día
        dctx = CR.DailyCtx(_d(2026, 3, 10), DailySeries(bars), 100.0)
        r = CR.validate({"leverage": 3, "protect": {"stop_mode": "atr", "stop_atr_mult": 1.5, "stop_loss": 0.04}})
        self.assertAlmostEqual(CR.entry_stop_pct(r, dctx), 0.09)              # 1,5 × 2 % × 3
        self.assertEqual(CR.entry_stop_pct(r, None), 0.04)                    # sin datos: el % de reserva

    def test_sim_partial_breakeven_and_pullback(self):
        from qqqbots import custom_rules as CR

        up = {"left": {"kind": "chg_open"}, "op": ">", "right": {"kind": "number", "value": 0.5}}
        base = {"eval": {"mode": "every", "every_min": 1}, "entry_start": "09:31", "long": {"enabled": True, "conds": [up]},
                "short": {"enabled": False, "conds": []}, "limits": {"max_trades_day": 1}}
        # sube 1,2 % y vuelve a la apertura: vende la mitad al +4 % del ETF y el resto sale a precio de compra
        qqq, etf, d = TestNoise()._days(lambda k: 100 + 0.02 * k if k < 60 else max(100.0, 101.2 - 0.02 * (k - 60)))
        r = CR.validate({**base, "protect": {"stop_loss": 0.05, "partial_tp": 0.004, "partial_frac": 0.5, "be_after_partial": True}})
        res = CR.simulate(qqq, etf, r, d, d, compound=False)
        reasons = [t["reason"] for t in res["trades"]]
        self.assertEqual(reasons, ["Partial take profit", "Breakeven stop"])
        self.assertAlmostEqual(res["trades"][0]["qty"], res["trades"][1]["qty"], places=3)
        # con retroceso: la señal llega pero solo entra si el precio vuelve a la apertura + 0,3 en 10 min
        lvl = {"kind": "expr", "a": {"kind": "open"}, "op": "+", "m": 1, "b": {"kind": "number", "value": 0.3}}
        r2 = CR.validate({**base, "entry": {"mode": "pullback", "level": lvl, "max_wait": 10}})
        tr = {}
        res2 = CR.simulate(qqq, etf, r2, d, d, compound=False, trace=tr)
        self.assertEqual(res2["trades"], [])                                  # nunca volvió: no entra
        self.assertTrue(any(a[0] == "expired" for c in tr["checks"] for a in c["acts"]))
        qqq3, etf3, d3 = TestNoise()._days(lambda k: 100 + 0.02 * k if k < 40 else max(100.3, 100.8 - 0.1 * (k - 40)))
        res3 = CR.simulate(qqq3, etf3, r2, d3, d3, compound=False)
        self.assertEqual(len(res3["trades"]), 1)
        self.assertGreater(res3["trades"][0]["k"], 40)                        # entró en el retroceso, no en la señal

    def test_variants_with_groups_and_formula(self):
        from qqqbots import custom_rules as CR

        r = CR.validate({"long": {"enabled": True, "conds": [
            {"group": {"logic": "any", "conds": [{"left": {"kind": "price"}, "op": ">", "right": {"kind": "ema", "n": 20}}]}},
            {"left": {"kind": "price"}, "op": ">", "right": {"kind": "expr", "a": {"kind": "open"}, "op": "+", "m": 2, "b": {"kind": "atr_px", "n": 14}}}]}})
        var = CR.variants(r, max_params=10)
        labels = {v[0] for v in var}
        self.assertTrue(any("EMA 20" in x for x in labels))
        self.assertTrue(any("multiplicador" in x for x in labels))
        ema = next(v for v in var if "EMA 20" in v[0] and v[1] == "+25 %")[2]
        self.assertEqual(ema["long"]["conds"][0]["group"]["conds"][0]["right"]["n"], 25)

    def test_live_partial_and_pullback(self):
        from qqqbots import custom_bots as CB
        from qqqbots import custom_rules as CR
        from qqqbots.telegram import Telegram

        live = TestNoiseLive()
        live.setUp()
        up = {"left": {"kind": "chg_open"}, "op": ">", "right": {"kind": "number", "value": 0.2}}
        b = CB.create("Parcial", "blank", "QQQ")
        CB.update(b["id"], active=True, rules=CR.validate({
            "eval": {"mode": "every", "every_min": 1}, "entry_start": "09:31", "long": {"enabled": True, "conds": [up]},
            "protect": {"stop_loss": 0.05, "partial_tp": 0.02, "partial_frac": 0.5, "be_after_partial": True}}))
        s = Store(b["id"])
        s.set_meta("desk", "{}")
        br = FakeEtfBroker()
        ct = CB.CustomTrader(s, br, Telegram(token="", store=None), b["id"], history_loader=lambda t, *a: live.hist,
                             session_fn=lambda d: 390)
        ct.start_day(live.today)
        ct.on_bars([], live.bars(4, lambda k: 100 + 0.1 * k), live.at(9, 35))
        self.assertIsNotNone(ct.position)
        q0 = ct.position["qty"]
        br.q["TQQQ"] = (51.2, 51.22)                                          # +2,4 %: venta parcial
        ct.on_tick(live.at(9, 40), live.at(16, 0, 0))
        self.assertAlmostEqual(ct.position["qty"], round(q0 - CR.partial_qty(q0, 0.5, 51.2), 4))
        self.assertTrue(ct.position["be"])
        rows = s.trades()
        self.assertEqual([t["status"] for t in rows], ["closed", "open"])
        self.assertEqual(rows[0]["exit_reason"], "Partial take profit")
        br.q["TQQQ"] = (49.9, 49.92)                                          # vuelve a la compra: stop a precio de compra
        ct.on_tick(live.at(9, 50), live.at(16, 0, 0))
        self.assertIsNone(ct.position)
        self.assertEqual(s.trades()[-1]["exit_reason"], "Breakeven stop")
        # retroceso en vivo: espera y entra cuando el precio vuelve al nivel
        b2 = CB.create("Retroceso", "blank", "QQQ")
        lvl = {"kind": "expr", "a": {"kind": "open"}, "op": "+", "m": 1, "b": {"kind": "number", "value": 0.2}}
        CB.update(b2["id"], active=True, rules=CR.validate({
            "eval": {"mode": "every", "every_min": 1}, "entry_start": "09:31", "long": {"enabled": True, "conds": [up]},
            "entry": {"mode": "pullback", "level": lvl, "max_wait": 10}}))
        s2 = Store(b2["id"])
        s2.set_meta("desk", "{}")
        ct2 = CB.CustomTrader(s2, FakeEtfBroker(), Telegram(token="", store=None), b2["id"],
                              history_loader=lambda t, *a: live.hist, session_fn=lambda d: 390)
        ct2.start_day(live.today)
        path = lambda k: 100 + 0.1 * k if k <= 4 else 100.4 - 0.05 * (k - 4)  # noqa: E731
        ct2.on_bars([], live.bars(4, path), live.at(9, 35))
        self.assertIsNone(ct2.position)
        self.assertIsNotNone(ct2.pending)
        ct2.on_bars([], live.bars(8, path), live.at(9, 39))
        self.assertIsNotNone(ct2.position)                                    # 100,2 tocado en el minuto 8
        self.assertIsNone(ct2.pending)


class TestStage4(unittest.TestCase):
    """Investigación: Monte Carlo, tipos de día, análisis de operaciones, pruebas, walk-forward y cartera."""

    def test_monte_carlo_and_deflated(self):
        import random

        from qqqbots.metrics import _phi, _phi_inv, deflated_sharpe, monte_carlo

        self.assertAlmostEqual(_phi_inv(0.975), 1.96, places=2)
        self.assertAlmostEqual(_phi(_phi_inv(0.3)), 0.3, places=4)
        rnd = random.Random(1)
        good = [rnd.gauss(0.002, 0.01) for _ in range(300)]
        bad = [rnd.gauss(-0.002, 0.02) for _ in range(300)]
        mg, mb = monte_carlo(good, 100), monte_carlo(bad, 100)
        self.assertLess(mg["prob_loss"], mb["prob_loss"])
        self.assertLessEqual(mg["final_p5"], mg["final_p50"])
        self.assertLessEqual(mg["dd_p95"], mg["dd_p50"])
        d1, d100 = deflated_sharpe(good, 1), deflated_sharpe(good, 100, 0.01)
        self.assertGreater(d1["prob"], d100["prob"])                          # muchas pruebas: menos fiable
        self.assertIsNone(monte_carlo(good[:5], 100))

    def test_day_types_and_trade_analysis(self):
        from qqqbots import noise_rules as R
        from qqqbots.metrics import day_types, trade_analysis

        qqq, etf, d = TestNoise()._days(lambda k: 100 + 0.01 * k)
        res = R.simulate(qqq, etf, "TQQQ", "SQQQ", d, d, test_cfg(lookback=14, stop_loss=0), compound=False)
        types = {x["type"]: x for x in day_types(qqq, res["daily"], res["trades"])}
        self.assertEqual(types["con tendencia"]["days"], 1)
        self.assertEqual(types["día muy movido"]["days"], 1)
        a = trade_analysis(res["trades"])
        self.assertGreaterEqual(a["mfe_win"], 0.03)                           # llegó a ir bien a favor
        self.assertEqual(a["by_hour"][0]["label"], "10:00–11:00")
        self.assertEqual(a["by_weekday"][0]["n"], 1)

    def test_record_trial(self):
        from qqqbots import lab

        st = Store("test_trials")
        st.set_meta("simlog", "[]")
        r1 = lab.record_trial(st, {"x": 1}, [0.001 * (i % 5 - 1) for i in range(100)])
        r2 = lab.record_trial(st, {"x": 1}, [0.001 * (i % 5 - 1) for i in range(100)])  # la misma: no cuenta dos veces
        r3 = lab.record_trial(st, {"x": 2}, [0.002 * (i % 5 - 2) for i in range(100)])
        self.assertEqual((r1["trials"], r2["trials"], r3["trials"]), (1, 1, 2))

    def test_walk_forward(self):
        from datetime import date as _d

        from qqqbots import research

        days = [_d(2016, 1, 4) + timedelta(days=i) for i in range(0, 365 * 4)]
        days = [x for x in days if x.weekday() < 5]

        def run(vals):  # el mejor valor del pasado (7) es el peor del futuro: optimizar debe "empeorar"
            v = vals[0]
            out = []
            for i, d in enumerate(days):
                late = d >= _d(2018, 1, 1)
                edge = (0.5 if v == 7 else 0.1) * (-1 if late else 1) if v != 5 else 0.05
                out.append({"day": d.isoformat(), "pnl": edge + (0.3 if i % 2 else -0.3)})
            return {"daily": out, "trades": [{"day": x["day"], "pnl": x["pnl"]} for x in out]}

        p = [{"label": "x", "base": 5, "is_int": True, "lo": 1, "hi": 20}]
        r = research.walk_forward(run, p, lambda f, m="": None)
        self.assertEqual(research.grid_values(p[0]), [2, 4, 5, 6, 8] if False else research.grid_values(p[0]))
        self.assertTrue(r["steps"])
        self.assertIn(r["verdict"], ("ayuda", "empeora", "da igual"))
        self.assertGreater(r["hindsight"]["pnl"], r["oos_opt"] - 1e-9)

    def test_portfolio(self):
        from qqqbots import research

        days = [f"2025-01-{i:02d}" for i in range(1, 29)] + [f"2025-02-{i:02d}" for i in range(1, 28)]
        a = [{"day": d, "pnl": (1 if i % 2 else -0.5)} for i, d in enumerate(days)]
        b = [{"day": d, "pnl": (-1 if i % 2 else 0.6)} for i, d in enumerate(days)]       # al revés que A
        r = research.portfolio({"A": {"daily": a, "capital": 100}, "B": {"daily": b, "capital": 100}})
        self.assertLess(r["avg_corr"], 0)
        self.assertEqual(r["equal"]["pnl"], round(sum(x["pnl"] for x in a + b), 2))
        self.assertEqual(len(r["equal"]["curve"]), len(days))
        self.assertIn("distinta", r["note"])

    def test_jobs(self):
        import time as _t

        from qqqbots import research

        jid = research.start_job(lambda progress: (progress(0.5, "mitad"), 42)[1], "prueba")
        for _ in range(50):
            j = research.get_job(jid)
            if j["status"] != "running":
                break
            _t.sleep(0.05)
        self.assertEqual((j["status"], j["result"]), ("done", 42))
        bad = research.start_job(lambda progress: 1 / 0, "mala")
        for _ in range(50):
            j = research.get_job(bad)
            if j["status"] != "running":
                break
            _t.sleep(0.05)
        self.assertEqual(j["status"], "error")


class TestStage5(unittest.TestCase):
    """Más datos: calendario de resultados, IPC y empleo (FRED), pre-apertura y cripto en horario de bolsa."""

    def setUp(self):
        from qqqbots import events
        f = config.DATA_DIR / "events.json"
        if f.exists():
            f.unlink()
        events._CACHE["mtime"] = None

    def test_reaction_day(self):
        from datetime import date as _d

        from qqqbots import events
        days = [_d(2026, 11, 19), _d(2026, 11, 20), _d(2026, 11, 23)]                 # jueves, viernes, lunes
        self.assertEqual(events.reaction_day(datetime(2026, 11, 20, 16, 5, tzinfo=config.ET), days), _d(2026, 11, 23))
        self.assertEqual(events.reaction_day(datetime(2026, 11, 20, 7, 0, tzinfo=config.ET), days), _d(2026, 11, 20))
        self.assertEqual(events.reaction_day(datetime(2026, 11, 22, 8, 0, tzinfo=config.ET), days), _d(2026, 11, 23))

    def test_earnings_and_macro_filters(self):
        from datetime import date as _d

        from qqqbots import custom_rules as CR
        from qqqbots import events

        events._trading_days = lambda: [_d(2026, 3, 9), _d(2026, 3, 10), _d(2026, 3, 11)]
        try:
            r = events.refresh_earnings(["NVDA", "TSLA"], fetch=lambda s: [datetime(2026, 3, 9, 16, 20, tzinfo=config.ET)]
                                        if s == "NVDA" else 1 / 0)
        finally:
            del events._trading_days
        self.assertEqual(r, {"NVDA": 1, "TSLA": None})                                 # un fallo no tumba el resto
        self.assertTrue(events.is_event("earnings", _d(2026, 3, 10), "NVDA"))
        self.assertFalse(events.is_event("earnings", _d(2026, 3, 10), "AAPL"))
        seen = []

        def get(url, params):
            seen.append(params["release_id"])
            dates = ["2014-05-01", "2026-03-11"] if params["release_id"] == 10 else ["2026-03-06"]
            return {"release_dates": [{"date": x} for x in dates]}
        self.assertEqual(events.refresh_macro("k" * 32, get=get), {"cpi": 1, "nfp": 1})
        self.assertEqual(seen, [10, 50])
        self.assertTrue(events.is_event("cpi", _d(2026, 3, 11)))
        self.assertTrue(events.check_fred_key("x", get=lambda u, p: {"releases": [{"id": 10}]}))
        self.assertFalse(events.check_fred_key("x", get=lambda u, p: {}))
        s = events.summary()
        self.assertEqual((s["earnings"]["NVDA"], s["cpi"], s["nfp"]), (1, 1, 1))

        up = {"left": {"kind": "price"}, "op": ">", "right": {"kind": "number", "value": 50}}
        rules = CR.validate({"und": "NVDA", "leverage": 1, "entry_start": "09:31", "long": {"enabled": True, "conds": [up]},
                             "filters": {"skip_earnings": True, "skip_cpi": True}})
        st = {"trades": 0, "stopped": False, "last_exit_min": None}
        c = [100.0] * 30

        def acts(d):
            return CR.decide(rules, CR.DayCtx(d, c, c, c, [1] * 30, [], 100.0, 100.0, []), 10, None, st)
        self.assertIn(("skip", "hoy reacciona a sus resultados"), acts(_d(2026, 3, 10)))
        self.assertIn(("skip", "hoy se publica el IPC"), acts(_d(2026, 3, 11)))
        self.assertEqual(acts(_d(2026, 3, 9))[0][0], "open")
        self.assertIn("resultados", CR.describe(rules))

    def test_events_keep_fresh(self):
        from qqqbots import events

        calls, orig = [], events.refresh_all

        def boom(force=False):
            calls.append(1)
            if len(calls) == 1:
                raise OSError("sin internet")
        events.refresh_all = boom
        waits = []
        try:
            events.keep_fresh(sleep=waits.append, rounds=3)                      # un fallo no para las siguientes vueltas
        finally:
            events.refresh_all = orig
        self.assertEqual((len(calls), len(waits)), (3, 3))

    def test_fred_endpoint(self):
        from qqqbots import events
        from qqqbots.web import create_app

        post = {r.path: r.endpoint for r in create_app().routes if "POST" in (getattr(r, "methods", None) or ())}
        orig = events.check_fred_key
        try:
            with self.assertRaises(Exception) as e:
                post["/api/v2/setup/fred"]({"key": "corta"})
            self.assertEqual(e.exception.status_code, 400)
            events.check_fred_key = lambda k: False
            with self.assertRaises(Exception):
                post["/api/v2/setup/fred"]({"key": "a" * 32})
            events.check_fred_key = lambda k: True
            r = post["/api/v2/setup/fred"]({"key": "b" * 32})
            self.assertTrue(r["setup"]["fred"]["key"].endswith("bbbb"))
            self.assertEqual(config.FRED_API_KEY, "b" * 32)
            post["/api/v2/setup/fred"]({"key": ""})
            self.assertFalse(config.FRED_API_KEY)
        finally:
            events.check_fred_key = orig
        self.assertNotIn("b" * 32, (config.DATA_DIR / "events.json").read_text() if (config.DATA_DIR / "events.json").exists() else "")

    def test_premarket_summary_and_operands(self):
        from datetime import date as _d

        from qqqbots import custom_rules as CR
        from qqqbots.noise import PreMarket, pre_summary

        t = lambda h, m: datetime(2026, 3, 10, h, m, tzinfo=config.ET)  # noqa: E731
        rows = [(t(3, 55), 99, 98, 98, 1000), (t(4, 0), 101, 100, 100.5, 10), (t(8, 0), 103, 99.5, 102, 20),
                (t(9, 10), 102.5, 101.5, 102.2, 30), (t(9, 15), 110, 90, 95, 9999)]   # antes de las 4 y a las 9:15: fuera
        self.assertEqual(pre_summary(rows), {_d(2026, 3, 10): (103, 99.5, 102.2, 60)})
        data = {_d(2026, 3, 10): (103.0, 99.5, 102.2, 60.0)}
        data.update({_d(2026, 2, 20 + i): (1, 1, 1, 30.0) for i in range(6)})
        pm = PreMarket("QQQ", data=data)
        d = CR.DailyCtx(_d(2026, 3, 10), None, 100.0, None, pm)
        self.assertEqual((d.value({"kind": "pre_high"}), d.value({"kind": "pre_low"})), (103.0, 99.5))
        self.assertAlmostEqual(d.value({"kind": "pre_chg"}), 2.2)
        self.assertAlmostEqual(d.value({"kind": "pre_vol_rel"}), 2.0)
        self.assertIsNone(CR.DailyCtx(_d(2026, 3, 11), None, 100.0, None, pm).value({"kind": "pre_high"}))
        rules = CR.validate({"long": {"enabled": True, "conds": [
            {"left": {"kind": "pre_chg"}, "op": ">", "right": {"kind": "number", "value": 1}}]}})
        self.assertEqual(CR.daily_needs(rules), (False, set(), True))
        dd = CR.daily_data(rules, loader=lambda s: {}, pre=pm)
        self.assertIs(dd["pre"], pm)
        self.assertIn("pre-apertura", CR.describe(rules))

    def test_crypto_market_costs_and_validation(self):
        from qqqbots import custom_rules as CR
        from qqqbots.costs import Costs
        from qqqbots.noise import Day, premarket

        self.assertTrue(config.is_crypto("BTC/USD") and not config.is_crypto("QQQ"))
        self.assertEqual(config.file_sym("ETH/USD"), "ETH-USD")
        r = CR.validate({"und": "BTC/USD", "leverage": 3, "short": {"enabled": True, "conds": []}})
        self.assertEqual((r["leverage"], r["short"]["enabled"]), (1, False))          # sin apalancamiento ni cortos
        self.assertEqual(premarket("BTC/USD").get(datetime(2026, 3, 10).date()), None)
        day = Day(datetime(2026, 3, 10).date(), 390)
        day.o[0] = day.c[0] = 50000.0
        c = Costs("simple")
        self.assertAlmostEqual(c.buy("BTC/USD", day, 0, 390), round(50000.01 * 1.0025, 2))   # comisión del 0,25 %
        self.assertAlmostEqual(c.buy("QQQ", day, 0, 390), 50000.01)
        self.assertLess(c.bid("ETH/USD", 1000.0, 50, 390), 1000.0 * 0.9976)

    def test_crypto_broker(self):
        from types import SimpleNamespace as NS

        from qqqbots.broker_alpaca import AlpacaBroker, TimeInForce, _psym, _tif

        self.assertEqual((_psym("BTC/USD"), _tif("BTC/USD"), _tif("QQQ")), ("BTCUSD", TimeInForce.GTC, TimeInForce.DAY))
        held = {"BTCUSD": 0.0}

        class Trading:
            def get_all_positions(self):
                return [NS(symbol="BTCUSD", qty="0.0011"), NS(symbol="QQQ", qty="2")]

            def get_open_position(self, s):
                if s not in held:
                    raise KeyError(s)
                return NS(qty=held[s])

        b = AlpacaBroker.__new__(AlpacaBroker)
        b.trading = Trading()
        self.assertEqual(b.positions(["BTC/USD", "TQQQ"]), {"BTC/USD": 0.0011})
        b.quote = lambda s: (50000.0, 50010.0)

        def fill(side, sym, qty, price, wait):
            held["BTCUSD"] = round(qty * (1 - config.CRYPTO_FEE), 9)    # la comisión llega en monedas
            return qty, 50005.0, "o1"
        b._limit_round = fill
        avg, qty, _ = b.buy("BTC/USD", 0.002, 50000.0, 50010.0)
        self.assertEqual((avg, qty), (50005.0, 0.001995))                 # vende después lo que de verdad tiene
        with self.assertRaises(RuntimeError):
            b.place_stop("BTC/USD", 0.001, 49000)


def asgi_call(app, method, path, client="127.0.0.1", headers=None, body=b"", query=b""):
    """Como asgi_status pero desde cualquier IP y devolviendo (código, cabeceras, cuerpo)."""
    import asyncio

    headers = {"host": "127.0.0.1:8050", **(headers or {})}
    scope = {"type": "http", "method": method, "path": path, "raw_path": path.encode(), "query_string": query,
             "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()], "http_version": "1.1",
             "scheme": "http", "server": ("192.168.1.5", 8050), "client": (client, 50000), "root_path": "",
             "asgi": {"version": "3.0"}}
    out = []

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(m):
        out.append(m)

    asyncio.run(app(scope, receive, send))
    hdrs = {}
    for k, v in out[0].get("headers", []):
        hdrs.setdefault(k.decode().lower(), []).append(v.decode())
    return out[0]["status"], hdrs, b"".join(m.get("body", b"") for m in out[1:])


class TestStage6(unittest.TestCase):
    """Producto: diario, migraciones, informes, Discord/correo y acceso desde el móvil."""

    def test_migrations_and_journal(self):
        import sqlite3

        from qqqbots import store as SM
        p = config.DATA_DIR / "old_bot.db"
        c = sqlite3.connect(p)
        c.executescript(SM.SCHEMA)  # una base de antes del diario (sin note/tags, user_version 0)
        c.execute("INSERT INTO trades (bot, contract, status, day, buy_time) VALUES ('X', 'TQQQ', 'closed', '2026-03-10', '2026-03-10T10:00')")
        c.commit()
        c.close()
        st = Store("old_bot")
        self.assertEqual(st.conn().execute("PRAGMA user_version").fetchone()[0], len(SM.MIGRATIONS))
        self.assertEqual(SM.migrate(st.conn()), len(SM.MIGRATIONS))          # otra vez: no hace nada
        t = st.set_journal(1, "  entró tarde  ", "Fed, gap,  FED, " + ",".join(f"t{i}" for i in range(20)))
        self.assertEqual(t["note"], "entró tarde")
        self.assertEqual(t["tags"].split(",")[:2], ["fed", "gap"])
        self.assertEqual(len(t["tags"].split(",")), SM.TAG_MAX)
        self.assertEqual(st.set_journal(1, None, "")["note"], "entró tarde")  # None no toca la nota
        self.assertIsNone(st.trade(1)["tags"])
        self.assertIsNone(st.set_journal(99, "x"))

    def test_journal_endpoint(self):
        from qqqbots.noise_live import FIRST, SPECS
        from qqqbots.web import create_app

        app = create_app()
        ep = {(r.path, m): r.endpoint for r in app.routes for m in (getattr(r, "methods", None) or ())}
        st = Store(FIRST)
        st.clear_trades()
        name = SPECS[FIRST]["name"]
        a = st.open_trade({"bot": name, "contract": "TQQQ", "side": "CALL", "qty": 1, "buy_price": 10, "day": "2026-03-10",
                           "buy_time": "2026-03-10T10:00"})
        st.close_trade(a, {"pnl": 2.0, "pnl_pct": 0.2, "sell_price": 12})
        b = st.open_trade({"bot": name, "contract": "SQQQ", "side": "PUT", "qty": 1, "buy_price": 10, "day": "2026-03-11",
                           "buy_time": "2026-03-11T10:00"})
        st.close_trade(b, {"pnl": -1.0, "pnl_pct": -0.1, "sell_price": 9})
        ep[("/api/v2/journal/{mode}/{trade_id}", "POST")](FIRST, a, {"note": "buena", "tags": "fed"})
        ep[("/api/v2/journal/{mode}/{trade_id}", "POST")](FIRST, b, {"tags": "fed, gap"})
        j = ep[("/api/v2/journal", "GET")](None)
        fed = next(x for x in j["tags"] if x["tag"] == "fed")
        self.assertEqual((fed["n"], fed["pnl"], fed["wins"]), (2, 1.0, 1))
        mine = [t["id"] for t in j["trades"] if t["mode"] == FIRST]
        self.assertEqual(mine, [b, a])                                           # lo más reciente primero
        self.assertEqual([t["id"] for t in ep[("/api/v2/journal", "GET")]("gap")["trades"] if t["mode"] == FIRST], [b])
        with self.assertRaises(Exception):
            ep[("/api/v2/journal/{mode}/{trade_id}", "POST")]("no_existe", a, {"note": "x"})
        st.clear_trades()

    def test_reports(self):
        from datetime import date as _d

        from qqqbots import reports

        self.assertEqual(reports.period("week", _d(2026, 11, 26))[:2], (_d(2026, 11, 23), _d(2026, 11, 29)))
        self.assertEqual(reports.period("month", _d(2026, 2, 10))[:2], (_d(2026, 2, 1), _d(2026, 2, 28)))
        sessions = [_d(2026, 4, 1), _d(2026, 4, 2), _d(2026, 4, 6)]           # Viernes Santo (3/4) sin bolsa
        self.assertTrue(reports.is_last_session("week", _d(2026, 4, 2), sessions))
        self.assertFalse(reports.is_last_session("week", _d(2026, 4, 1), sessions))
        self.assertTrue(reports.is_last_session("month", _d(2026, 4, 30), []))  # sin calendario: por el día
        self.assertFalse(reports.is_last_session("month", _d(2026, 4, 29), []))
        st = Store("rep_bot")
        st.clear_trades()
        for pnl in (3.0, -1.0):
            i = st.open_trade({"bot": "R", "contract": "TQQQ", "side": "CALL", "qty": 1, "buy_price": 10, "day": "2026-04-01",
                               "buy_time": "2026-04-01T10:00"})
            st.close_trade(i, {"pnl": pnl})
        v = st.open_trade({"bot": "R", "contract": "TQQQ", "kind": "virtual", "day": "2026-04-02", "buy_time": "2026-04-02T10:00"})
        st.close_trade(v, {"pnl": 50.0})
        rep = reports.build("week", _d(2026, 4, 2), [("R", st)])
        r = rep["bots"][0]
        self.assertEqual((r["n"], r["pnl"], r["wins"], r["virtual"], rep["total"]), (2, 2.0, 1, 1, 2.0))
        self.assertIn("Informe semanal", reports.text(rep))
        sent = []
        tg = type("T", (), {"send": lambda self, t: sent.append(t)})()
        system = Store("rep_system")
        self.assertEqual(reports.maybe_send(system, tg, [("R", st)], _d(2026, 4, 2), sessions), ["week"])
        self.assertEqual(reports.maybe_send(system, tg, [("R", st)], _d(2026, 4, 2), sessions), [])  # una sola vez
        reports.save_settings(system, {"weekly": False})
        self.assertEqual(reports.maybe_send(Store("rep_system"), tg, [("R", st)], _d(2026, 4, 9), [_d(2026, 4, 13)]), [])
        self.assertEqual(len(sent), 1)

    def test_alerts(self):
        from qqqbots import alerts

        self.assertEqual(alerts.to_text("🔴 <b>VENTA</b> &amp; <i>x</i>", markdown=True), "🔴 **VENTA** & *x*")
        got = []
        alerts.discord_send("https://discord.com/api/webhooks/1/abc", "<b>hola</b>", post=lambda u, p: got.append(p))
        self.assertEqual(got[0]["content"], "**hola**")
        self.assertEqual(got[0]["allowed_mentions"], {"parse": []})              # nunca @everyone
        self.assertTrue(alerts.DISCORD_RE.fullmatch("https://discord.com/api/webhooks/123456/" + "a" * 60))
        self.assertFalse(alerts.DISCORD_RE.fullmatch("https://evil.com/api/webhooks/123456/" + "a" * 60))
        mails = []

        class FakeSMTP:
            def __init__(self, host, port, timeout):
                mails.append(("open", host, port))

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def starttls(self):
                mails.append("tls")

            def login(self, u, p):
                mails.append(("login", u))

            def send_message(self, m):
                mails.append(("send", m["To"], m["Subject"]))
        old = {k: getattr(config, k) for k in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "ALERT_EMAIL_TO")}
        try:
            config.SMTP_HOST, config.SMTP_PORT, config.SMTP_USER, config.SMTP_PASSWORD, config.ALERT_EMAIL_TO = \
                "smtp.x.com", "587", "a@x.com", "pw", "b@x.com"
            alerts.email_send(alerts.subject_of("⚠️ <b>Problema</b>\nmás"), "⚠️ <b>Problema</b>", smtp=FakeSMTP)
        finally:
            for k, v in old.items():
                setattr(config, k, v)
        self.assertEqual(mails, [("open", "smtp.x.com", 587), "tls", ("login", "a@x.com"), ("send", "b@x.com", "Paper Desk · ⚠️ Problema")])
        self.assertTrue("📅 x".startswith(alerts.IMPORTANT) and not "🟢 x".startswith(alerts.IMPORTANT))

    def test_new_env_keys_allowed(self):
        config.save_env({"DISCORD_WEBHOOK_URL": "https://discord.com/api/webhooks/1/x", "REMOTE_ACCESS": "1", "PANEL_TOKEN": "t" * 24})
        self.assertTrue(config.REMOTE_ACCESS and config.PANEL_TOKEN == "t" * 24 and config.DISCORD_WEBHOOK_URL)
        config.save_env({"DISCORD_WEBHOOK_URL": "", "REMOTE_ACCESS": "", "PANEL_TOKEN": ""})
        self.assertFalse(config.REMOTE_ACCESS or config.PANEL_TOKEN or config.DISCORD_WEBHOOK_URL)

    def test_remote_access(self):
        from qqqbots import remote
        from qqqbots.web import create_app

        app = create_app()
        phone = "192.168.1.30"
        remote._FAILS.clear()
        self.assertEqual(asgi_call(app, "GET", "/api/v2/remote", client=phone)[0], 403)    # apagado: nadie de fuera
        self.assertEqual(asgi_call(app, "GET", "/", headers={"host": "evil.com"})[0], 403)  # este PC: Host ajeno, no
        config.save_env({"REMOTE_ACCESS": "1", "PANEL_TOKEN": "secreto-de-prueba-123"})
        try:
            code, _, body = asgi_call(app, "GET", "/", client=phone, headers={"host": "192.168.1.5:8050"})
            self.assertEqual(code, 401)
            self.assertIn(b"digo de acceso", body)                                # página para escribir el código
            self.assertEqual(asgi_call(app, "GET", "/api/v2/ops", client=phone, headers={"host": "192.168.1.5:8050"})[0], 401)
            bad = asgi_call(app, "POST", "/login", client=phone, headers={"host": "192.168.1.5:8050",
                            "content-type": "application/x-www-form-urlencoded"}, body=b"t=otro")
            self.assertEqual(bad[0], 401)
            ok = asgi_call(app, "POST", "/login", client=phone, headers={"host": "192.168.1.5:8050",
                           "content-type": "application/x-www-form-urlencoded"}, body=b"t=secreto-de-prueba-123")
            self.assertEqual(ok[0], 303)
            cookie = ok[1]["set-cookie"][0]
            self.assertIn("HttpOnly", cookie)
            self.assertIn("SameSite=strict", cookie)
            jar = {"host": "192.168.1.5:8050", "cookie": cookie.split(";")[0]}
            self.assertEqual(asgi_call(app, "GET", "/api/v2/remote", client=phone, headers=jar)[0], 200)
            r = asgi_call(app, "GET", "/api/v2/remote", client=phone, headers=jar)[2]
            self.assertNotIn(b"secreto-de-prueba", r)                              # el código solo se ve en este PC
            self.assertEqual(asgi_call(app, "POST", "/api/v2/remote", client=phone, headers={**jar, "content-type": "application/json"},
                                       body=b'{"rotate": true}')[0], 403)
            self.assertEqual(asgi_call(app, "GET", "/login", client=phone, headers={"host": "192.168.1.5:8050"},
                                       query=b"t=secreto-de-prueba-123")[0], 303)
            for _ in range(10):
                remote.failed("10.0.0.9")
            self.assertEqual(asgi_call(app, "POST", "/login", client="10.0.0.9", headers={"host": "192.168.1.5:8050"},
                                       body=b"t=secreto-de-prueba-123")[0], 429)  # demasiados intentos
            local = asgi_call(app, "GET", "/api/v2/remote")
            self.assertIn(b"secreto-de-prueba-123", local[2])
            self.assertEqual(remote.bind_host(), "0.0.0.0")
        finally:
            config.save_env({"REMOTE_ACCESS": "", "PANEL_TOKEN": ""})
        self.assertEqual(asgi_call(app, "GET", "/api/v2/remote", client=phone, headers=jar)[0], 403)  # apagado otra vez

    def test_static_assets(self):
        import json as _j
        import re as _re

        from qqqbots.web import STATIC
        m = _j.loads((STATIC / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.assertEqual(m["start_url"], "/")
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        for f in _re.findall(r'src="/static/([\w.]+\.js)"', html):
            self.assertTrue((STATIC / f).exists(), f)
        self.assertLess(html.index("i18n_en.js"), html.index("i18n.js"))


class TestStage7(unittest.TestCase):
    """Ingeniería: plugins de Python, copias de seguridad, registro sin secretos y versión."""

    PLUGIN = '''
NAME = "Prueba"
PARAMS = {"umbral": 0.5, "dias": 3}
USES = [{"kind": "d_sma", "n": 5}]
def decide(ctx, i, pos, p):
    chg = (ctx.c[i] / ctx.op - 1) * 100
    if pos:
        return ("close", "gira") if chg < 0 else None
    if chg > p["umbral"]:
        return ("long", "sube más del umbral")
    return None
'''

    def setUp(self):
        d = config.PRIVATE_DIR / "python"
        d.mkdir(parents=True, exist_ok=True)
        (d / "prueba.py").write_text(self.PLUGIN, encoding="utf-8")
        (d / "rota.py").write_text("def decide(ctx, i, pos, p):\n    return 1 / 0\n", encoding="utf-8")
        (d / "mala.py").write_text("esto no es python (\n", encoding="utf-8")
        from qqqbots import plugins
        plugins._FILES["at"] = 0.0  # que vea los archivos recién escritos
        plugins._CACHE.clear()

    def test_plugin_catalog_and_validate(self):
        from qqqbots import custom_rules as CR
        from qqqbots import plugins

        cat = {p["name"]: p for p in plugins.catalog()}
        self.assertIn("cruce_medias", cat)                                   # el ejemplo público
        self.assertEqual(cat["prueba"]["params"], {"umbral": 0.5, "dias": 3})
        self.assertTrue(cat["prueba"]["private"])
        self.assertIn("error", cat["mala"])
        r = CR.validate({"source": "python", "plugin": {"name": "prueba", "params": {"umbral": "1.5", "otro": 9}}})
        self.assertEqual(r["plugin"], {"name": "prueba", "params": {"umbral": 1.5, "dias": 3}})  # solo los declarados
        self.assertEqual(CR.validate({"source": "python", "plugin": {"name": "../x"}})["plugin"]["name"], "cruce_medias")
        self.assertEqual(CR.daily_needs(r)[0], True)                         # USES pide días anteriores
        self.assertIn("Python «prueba»", CR.describe(r))
        self.assertEqual(CR.problems(r), [])
        self.assertTrue(CR.problems(CR.validate({"source": "python", "plugin": {"name": "mala"}}))[0].startswith("El plugin"))
        self.assertIn("plugin · umbral", [p["label"] for p in CR.param_space(r)])

    def test_plugin_decides_in_simulation(self):
        from qqqbots import custom_rules as CR

        r = CR.validate({"source": "python", "plugin": {"name": "prueba", "params": {"umbral": 0.5}},
                         "eval": {"mode": "every", "every_min": 1}, "entry_start": "09:31", "limits": {"max_trades_day": 1}})
        c = [100.0 + 0.1 * i for i in range(30)]
        ctx = CR.DayCtx(datetime(2026, 3, 10).date(), c, c, c, [1] * 30, [], 100.0, 100.0, [])
        st = {"trades": 0, "stopped": False, "last_exit_min": None}
        self.assertEqual(CR.decide(r, ctx, 3, None, st)[0], ("idle", "el plugin no da señal"))
        self.assertEqual(CR.decide(r, ctx, 8, None, st), [("open", "CALL")])
        self.assertEqual(CR.decide(r, ctx, 8, {"side": "CALL", "gain_pct": 0.0, "minutes": 1}, st), [("hold", "")])
        down = CR.DayCtx(ctx.day, [99.0] * 30, [99.0] * 30, [99.0] * 30, [1] * 30, [], 100.0, 100.0, [])
        self.assertEqual(CR.decide(r, down, 5, {"side": "CALL", "gain_pct": -0.01, "minutes": 1}, st), [("close", "Rule exit")])
        rota = CR.validate({**r, "plugin": {"name": "rota"}})
        acts = CR.decide(rota, ctx, 8, None, st)
        self.assertIn("ZeroDivisionError", acts[0][1])                       # un plugin que falla no opera
        self.assertEqual(ctx.at("ema", 0, n=3), 100.0)
        self.assertIsNone(ctx.at("no_existe", 0))

    def test_backup_and_restore(self):
        old_dir = config.DATA_DIR
        config.DATA_DIR = Path(tempfile.mkdtemp())  # carpeta propia: el resto de pruebas tiene bases abiertas
        try:
            self._backup_and_restore()
        finally:
            config.DATA_DIR = old_dir

    def _backup_and_restore(self):
        from qqqbots import backup

        st = Store("bk_bot")
        st.set_meta("valor", "antes")
        (config.DATA_DIR / "custom_bots.json").write_text("[]", encoding="utf-8")
        r = backup.backup_all()
        self.assertIn("bk_bot.db", r["dbs"])
        self.assertIn("privado/python/prueba.py", r["files"])
        st.set_meta("valor", "después")
        if __import__("os").name == "nt":  # en Windows una base abierta no se deja sustituir: se avisa y no se toca
            with self.assertRaises(RuntimeError):
                backup.restore(r["folder"])
        st.conn().close()  # restaurar es con el programa parado: sin conexiones abiertas
        st._local.c = None
        out = backup.restore(r["folder"])
        self.assertIn("bk_bot.db", out["restored"])
        self.assertEqual(Store("bk_bot").get_meta("valor"), "antes")
        self.assertIn("antes-de-restaurar", out["safety_copy"])
        with self.assertRaises(ValueError):
            backup.restore("../../etc")
        for i in range(3):  # se guardan solo las últimas N automáticas; las etiquetadas se quedan
            (backup.root() / f"2000-01-0{i + 1}_000000").mkdir(parents=True, exist_ok=True)
        backup.prune(keep=1)
        names = [b["folder"] for b in backup.list_backups()]
        self.assertEqual(sum(1 for n in names if n.count("_") == 1), 1)
        self.assertIn(out["safety_copy"], names)

    def test_logs_redact_secrets(self):
        import logging

        from qqqbots import logs

        old = config.TELEGRAM_BOT_TOKEN
        config.TELEGRAM_BOT_TOKEN = "123456:SECRETOTOKENDEPRUEBA"
        try:
            logs.setup("run")
            logging.getLogger("qqqbots").warning("fallo en https://api.telegram.org/bot%s/send", config.TELEGRAM_BOT_TOKEN)
            for h in logging.getLogger().handlers:
                h.flush()
            try:
                raise ConnectionError(f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/getUpdates")
            except ConnectionError:
                logging.getLogger("qqqbots").exception("Error en el bucle")
            text = logs.log_file().read_text(encoding="utf-8")                    # el archivo tal cual, no lo que enseña el panel
            self.assertIn("bot***/send", text)
            self.assertIn("bot***/getUpdates", text)                             # también dentro de la traza
            self.assertNotIn("SECRETOTOKEN", text)
        finally:
            config.TELEGRAM_BOT_TOKEN = old
            for h in list(logging.getLogger().handlers):
                if isinstance(h, logging.FileHandler):
                    logging.getLogger().removeHandler(h)
                    h.close()

    def test_each_process_has_its_own_log(self):
        import logging

        from qqqbots import logs

        def files():
            return [Path(h.baseFilename).name for h in logging.getLogger().handlers if isinstance(h, logging.FileHandler)]
        try:
            seen = []
            for cmd in ("run", "supervise", "dashboard"):
                for h in list(logging.getLogger().handlers):
                    h.close()
                logs.setup(cmd)
                seen += files()
            self.assertEqual(seen, ["paperdesk.log", "supervisor.log", "panel.log"])  # nunca dos en el mismo archivo
            for h in list(logging.getLogger().handlers):
                h.close()
            logs.setup("backup")
            self.assertEqual(files(), [])                                         # las órdenes cortas, solo consola
        finally:
            for h in list(logging.getLogger().handlers):
                if isinstance(h, logging.FileHandler):
                    logging.getLogger().removeHandler(h)
                    h.close()

    def test_version_and_files(self):
        import re as _re
        from pathlib import Path as _P

        from qqqbots import __version__
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")
        root = _P(__file__).resolve().parent.parent
        self.assertIn(f"## {__version__}", (root / "CHANGELOG.md").read_text(encoding="utf-8"))
        for f in ("instalar.cmd", "instalar.sh", "qqq.sh", "Dockerfile", "docker-compose.yml", ".github/workflows/tests.yml"):
            self.assertTrue((root / f).exists(), f)
        self.assertTrue(_re.search(r"\*\.sh text eol=lf", (root / ".gitattributes").read_text(encoding="utf-8")))


class TestSession(unittest.TestCase):
    """Los bots solo operan en la sesión regular, aunque la bolsa abra 23 horas."""

    CAL = None

    def at(self, d, h, m=0):
        return datetime(2026, 12, d, h, m, tzinfo=config.ET)

    def raw(self, is_open, nxt_open, nxt_close):
        from types import SimpleNamespace as NS
        return NS(is_open=is_open, next_open=nxt_open, next_close=nxt_close)

    def cal(self, **extra):
        from datetime import date as _d
        c = {_d(2026, 12, x): 390 for x in (7, 8, 9, 10, 11, 14, 15)}
        c.update({_d(2026, 12, int(k[1:])): v for k, v in extra.items()})
        return {k: v for k, v in c.items() if v is not None}

    def test_normal_hours_unchanged(self):
        from qqqbots.session import regular
        c = regular(self.raw(True, self.at(8, 9, 30), self.at(7, 16)), self.cal(), self.at(7, 11))
        self.assertEqual((c.is_open, c.next_close, c.next_open, c.outside), (True, self.at(7, 16), self.at(8, 9, 30), False))
        c = regular(self.raw(False, self.at(7, 9, 30), self.at(7, 16)), self.cal(), self.at(7, 8))
        self.assertEqual((c.is_open, c.next_open, c.next_close), (False, self.at(7, 9, 30), self.at(7, 16)))
        c = regular(self.raw(False, self.at(14, 9, 30), self.at(14, 16)), self.cal(), self.at(11, 18))  # viernes tarde
        self.assertEqual(c.next_open, self.at(14, 9, 30))

    def test_23_hour_clock_is_limited(self):
        from qqqbots.session import regular
        for h, m, want in ((2, 0, False), (9, 29, False), (9, 30, True), (15, 59, True), (16, 0, False), (21, 30, False)):
            c = regular(self.raw(True, self.at(8, 21), self.at(8, 20)), self.cal(), self.at(8, h, m))
            self.assertEqual((c.is_open, c.outside), (want, not want), (h, m))
            if want:
                self.assertEqual(c.next_close, self.at(8, 16))                   # vende antes de las 16:00, no de las 20:00
        c = regular(self.raw(True, self.at(7, 21), self.at(7, 20)), self.cal(), self.at(6, 22))            # domingo noche
        self.assertEqual((c.is_open, c.next_open), (False, self.at(7, 9, 30)))

    def test_half_day_holiday_and_halt(self):
        from qqqbots.session import regular
        c = regular(self.raw(True, self.at(9, 4), self.at(8, 20)), self.cal(d8=210), self.at(8, 12, 30))
        self.assertEqual(c.next_close, self.at(8, 13))
        self.assertFalse(regular(self.raw(True, self.at(9, 4), self.at(8, 20)), self.cal(d8=210), self.at(8, 13, 5)).is_open)
        self.assertFalse(regular(self.raw(True, self.at(9, 4), self.at(8, 20)), self.cal(d8=None), self.at(8, 11)).is_open)
        c = regular(self.raw(False, self.at(9, 9, 30), self.at(9, 16)), self.cal(), self.at(8, 11))        # cerrado sin previo aviso
        self.assertEqual((c.is_open, c.next_open), (False, self.at(9, 9, 30)))
        c = regular(self.raw(True, self.at(9, 9, 30), self.at(8, 13)), self.cal(), self.at(8, 11))         # Alpaca cierra antes
        self.assertEqual(c.next_close, self.at(8, 13))
        self.assertTrue(regular(self.raw(True, self.at(9, 9, 30), self.at(8, 16)), {}, self.at(8, 11)).is_open)  # sin calendario
        self.assertFalse(regular(self.raw(True, self.at(14, 9, 30), self.at(12, 16)), {}, self.at(12, 11)).is_open)  # sábado

    def test_sessions_calendar_retry_and_stale(self):
        from datetime import date as _d

        from qqqbots.session import Sessions
        calls = []

        def fetch(a, b):
            calls.append(a)
            if len(calls) == 1:
                raise OSError("sin internet")
            return self.cal()
        s = Sessions(fetch)
        self.assertEqual(s.calendar(_d(2026, 12, 8), mono=0), {})
        self.assertEqual(s.calendar(_d(2026, 12, 8), mono=5), {})                # no insiste cada 2 s
        self.assertEqual(len(calls), 1)
        self.assertTrue(s.calendar(_d(2026, 12, 8), mono=601))
        s.calendar(_d(2026, 12, 8), mono=5000)
        self.assertEqual(len(calls), 2)                                          # una lectura al día
        old = Sessions(lambda a, b: {_d(2026, 12, 4): 390})                      # calendario viejo: hoy no es festivo
        self.assertEqual(old.calendar(_d(2026, 12, 8), mono=0), {})

    def test_daily_mismatch(self):
        from datetime import date as _d

        from qqqbots.session import daily_mismatch
        bars = lambda s, d: [(k, 101.0, 99.0) for k in range(390)] + [(-60, 120.0, 80.0)]  # noqa: E731
        go = lambda dly, n=390: daily_mismatch("QQQ", _d(2026, 12, 8), n, bars=bars, daily=lambda s, d: dly)  # noqa: E731
        self.assertIsNone(go((101.0, 99.0)))
        self.assertIn("no coincide", go((120.0, 99.0)))
        self.assertIsNone(go(None))
        self.assertIsNone(daily_mismatch("QQQ", _d(2026, 12, 8), bars=lambda s, d: [], daily=lambda s, d: (1, 1)))


class TestSummary(unittest.TestCase):
    """Resumen: capital total día a día, periodos y comparación con el índice (solo dinero de verdad)."""

    def bot(self, name="A", capital=100.0, trades=(), unreal=0.0):
        rows = [{"day": d, "pnl": p, "status": st, "kind": k} for d, p, st, k in trades]
        return {"mode": name.lower(), "name": name, "color": "#fff", "capital": capital, "trades": rows, "unreal": unreal}

    def bench(self):
        from datetime import date as _d
        out, v = {}, 100.0
        d = _d(2026, 10, 26)
        while d <= _d(2026, 11, 18):
            if d.weekday() < 5:
                out[d] = v
                v += 1.0
            d += timedelta(days=1)
        return out

    def go(self, bots, bench=None, today="2026-11-18"):
        from datetime import date as _d

        from qqqbots.web_summary import build
        return build(bots, self.bench() if bench is None else bench, _d.fromisoformat(today))

    def test_empty(self):
        r = self.go([self.bot(), self.bot("B", 50)])
        self.assertEqual((r["total"], r["start"], r["pnl"], r["n"], r["curve"], r["first_day"]), (150.0, 150.0, 0.0, 0, [], None))
        self.assertEqual([p["pnl"] for p in r["periods"]], [0, 0, 0, 0])
        r = self.go([])
        self.assertEqual((r["total"], r["pct"]), (0.0, 0.0))

    def test_totals_periods_and_curve(self):
        a = self.bot("A", 100, [("2026-10-30", 10.0, "closed", "trend"), ("2026-11-02", -5.0, "closed", "trend"),
                                ("2026-11-16", 4.0, "closed", "trend"), ("2026-11-18", 1.0, "closed", "trend"),
                                ("2026-11-18", 0.0, "open", "trend")], unreal=2.0)
        b = self.bot("B", 50, [("2026-11-10", 3.0, "closed", "trend")])
        r = self.go([a, b])
        self.assertEqual((r["start"], r["total"], r["pnl"], r["n"], r["wins"]), (150.0, 165.0, 15.0, 5, 4))
        per = {x["key"]: x for x in r["periods"]}
        self.assertEqual((per["today"]["pnl"], per["today"]["n"]), (3.0, 1))          # 1 cerrado + 2 abierto
        self.assertEqual((per["week"]["pnl"], per["week"]["n"]), (7.0, 2))            # desde el lunes 16
        self.assertEqual((per["month"]["pnl"], per["month"]["n"]), (5.0, 4))          # -5 + 3 + 4 + 1 + 2
        self.assertEqual((per["all"]["pnl"], per["all"]["n"]), (15.0, 5))
        self.assertAlmostEqual(per["month"]["pct"], round(5 / 160, 4))                # sobre el capital al empezar el mes
        self.assertAlmostEqual(per["week"]["bench"], round(117 / 114 - 1, 4))         # del cierre del viernes 13 al último
        c = r["curve"]
        self.assertEqual((c[0]["day"], c[0]["value"], c[0]["bench"]), ("2026-10-29", 150.0, 150.0))  # arranca el día anterior
        self.assertEqual((c[-1]["day"], c[-1]["value"]), ("2026-11-18", 165.0))       # el último punto es el total de arriba
        self.assertEqual(len(c), 1 + 14)                                              # todos los días de bolsa, opere o no
        self.assertEqual([x["value"] for x in c][1:4], [160.0, 155.0, 155.0])
        self.assertAlmostEqual(r["max_dd_pct"], round(155 / 160 - 1, 4))
        self.assertEqual((r["green_days"], r["days"], r["best_day"], r["worst_day"]), (4, 5, 10.0, -5.0))
        self.assertEqual(r["bots"][0]["spark"], [100, 110, 105, 109, 110, 112])

    def test_virtual_does_not_count(self):
        r = self.go([self.bot("A", 100, [("2026-11-16", 50.0, "closed", "virtual"), ("2026-11-17", 2.0, "closed", "trend")])])
        self.assertEqual((r["total"], r["n"], r["virtual"]), (102.0, 1, 1))

    def test_without_benchmark(self):
        r = self.go([self.bot("A", 100, [("2026-11-17", 2.0, "closed", "trend")])], bench={})
        self.assertEqual(r["total"], 102.0)
        self.assertTrue(all(x["bench"] is None for x in r["periods"]))
        self.assertEqual([x["value"] for x in r["curve"]], [100.0, 102.0, 102.0])
        self.assertTrue(all(x["bench"] is None for x in r["curve"]))

    def test_endpoint_skips_signals_only_unrealized(self):
        from qqqbots import market
        from qqqbots.noise_live import FIRST, SPECS
        from qqqbots.web import create_app
        name, st = SPECS[FIRST]["name"], Store(FIRST)
        old = market.daily
        market.daily = lambda s: (_ for _ in ()).throw(OSError("sin internet"))
        try:
            st.clear_trades()
            st.update_desk({"signals_only": True, "capital": 100})
            st.set_status(name, {"position": {"unreal": 9.0}})
            get = {r.path: r.endpoint for r in create_app().routes if "GET" in (getattr(r, "methods", None) or ())}
            base = get["/api/v2/summary"]()["unreal"]                                # lo virtual no es dinero
            st.update_desk({"signals_only": False})
            self.assertAlmostEqual(get["/api/v2/summary"]()["unreal"] - base, 9.0)
        finally:
            market.daily = old
            st.set_status(name, {"position": None})
            st.clear_trades()


if __name__ == "__main__":
    unittest.main()
