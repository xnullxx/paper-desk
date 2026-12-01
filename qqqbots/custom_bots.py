"""Bots creados desde el panel: registro (qqqbots_data/custom_bots.json) y bot en vivo (CustomTrader).

Cada bot tiene un id "cb_xxxxxx" que es también su modo del panel y el nombre de su base (qqqbots_data/cb_xxxxxx.db,
con su capital, reinversión, operaciones y estado). El programa principal mira el registro cada ~30 s: arranca los
bots activados y deja de mover los desactivados en cuanto no tienen posición.
"""
from __future__ import annotations

import json
import logging
import os
import secrets
import threading
from datetime import datetime, time, timedelta

from . import config
from . import custom_rules as CR
from .noise_live import NoiseTrader, label_of
from .telegram import msg_sold as tg_msg_sold

log = logging.getLogger("qqqbots")
FINAL = ("filled", "canceled", "expired", "rejected", "done_for_day")  # órdenes que ya no van a cambiar
_LOCK = threading.Lock()
_CACHE: dict = {"mtime": None, "data": None}
MAX_MARKETS = 7  # de más, aparte del principal
PALETTE = ["#a78bfa", "#facc15", "#34d399", "#fb923c", "#60a5fa", "#f87171", "#2dd4bf", "#e879f9"]


def _path():
    return config.DATA_DIR / "custom_bots.json"


def load_all(include_archived: bool = False) -> list[dict]:
    p = _path()
    try:
        mt = p.stat().st_mtime
    except FileNotFoundError:
        return []
    with _LOCK:
        if _CACHE["mtime"] != mt or _CACHE.get("path") != str(p):
            _CACHE.update(mtime=mt, path=str(p), data=json.loads(p.read_text(encoding="utf-8")).get("bots", []))
        bots = json.loads(json.dumps(_CACHE["data"]))
    _resolve(bots)
    return [b for b in bots if include_archived or not b.get("archived")]


def _resolve(bots: list[dict]) -> None:
    """Un bot puede operar en varios mercados: cada mercado de más es otro bot que hereda las reglas, el nombre y el estado
    del principal ("parent"). Así cada uno tiene su dinero, su historial y sus límites, y se edita en un solo sitio."""
    by = {b["id"]: b for b in bots}
    for b in bots:
        p = by.get(b.get("parent"))
        if not p:
            continue
        b["rules"] = CR.for_market(p["rules"], b["und"])
        b["name"] = market_name(p["name"], b["und"])
        b["color"], b["template"] = p["color"], p.get("template", "blank")
        b["archived"] = bool(b.get("off") or p.get("archived"))
        b["active"] = bool(p.get("active")) and not b["archived"]


def market_name(name: str, und: str) -> str:
    return f"{name[:32]} · {und}"


def children(bot_id: str, include_off: bool = False) -> list[dict]:
    return [b for b in load_all(include_archived=True) if b.get("parent") == bot_id and (include_off or not b.get("off"))]


def set_markets(bot_id: str, unds: list[str]) -> list[dict]:
    """Deja el bot en exactamente esos mercados de más (además del suyo). Los que se quitan se apagan y conservan su
    historial; si vuelven, lo recuperan."""
    bots = load_all(include_archived=True)
    main = next(b for b in bots if b["id"] == bot_id)
    want = [u for u in dict.fromkeys(unds) if u in CR.UNDERLYINGS and u != CR.validate(main["rules"])["und"]][:MAX_MARKETS]
    now = datetime.now(config.ET).isoformat()
    for b in bots:
        if b.get("parent") == bot_id:
            b["off"] = b["und"] not in want
            b["updated"] = now
    have = {b["und"] for b in bots if b.get("parent") == bot_id}
    for u in want:
        if u not in have:
            bots.append({"id": "cb_" + secrets.token_hex(3), "parent": bot_id, "und": u, "off": False, "name": market_name(main["name"], u),
                         "color": main["color"], "rules": CR.for_market(main["rules"], u), "template": main.get("template", "blank"),
                         "active": False, "archived": False, "created": now, "updated": now, "validation": None})
    _save_all(bots)
    return children(bot_id)


def _save_all(bots: list[dict]) -> None:
    p = _path()
    tmp = p.with_suffix(".tmp")
    with _LOCK:
        tmp.write_text(json.dumps({"bots": bots}, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
        _CACHE["mtime"] = None


def get(bot_id: str) -> dict | None:
    return next((b for b in load_all(include_archived=True) if b["id"] == bot_id), None)


def exists(bot_id: str) -> bool:
    return isinstance(bot_id, str) and bot_id.startswith("cb_") and get(bot_id) is not None


def update(bot_id: str, **patch) -> dict:
    bots = load_all(include_archived=True)
    for b in bots:
        if b["id"] == bot_id:
            b.update(patch)
            b["updated"] = datetime.now(config.ET).isoformat()
            _save_all(bots)
            return b
    raise KeyError(bot_id)


def create(name: str, template: str = "blank", und: str = "QQQ", rules: dict | None = None) -> dict:
    bots = load_all(include_archived=True)
    used = {b["color"] for b in bots if not b.get("archived")}
    now = datetime.now(config.ET).isoformat()
    name = (name or "").strip()[:40] or f"Bot {len(bots) + 1}"
    bot = {"id": "cb_" + secrets.token_hex(3), "name": name,
           "color": next((c for c in PALETTE if c not in used), PALETTE[len(bots) % len(PALETTE)]),
           "rules": CR.validate(rules) if rules else CR.from_template(template, und), "template": template,
           "active": False, "archived": False, "created": now, "updated": now, "validation": None}
    bots.append(bot)
    _save_all(bots)
    return bot


def spec_for(bot: dict) -> dict:
    r = CR.validate(bot["rules"])
    pairs = CR.UNDERLYINGS[r["und"]]["pairs"]
    bull, bear = pairs[r["leverage"]]
    return {"name": bot["name"], "und": r["und"], "bull": bull, "bear": bear, "color": bot["color"],
            "tag": f"⚙️ {bot['name']} · ", "pairs": pairs, "custom": True}


# ============================================================================= bot en vivo

class CustomTrader(NoiseTrader):
    """Mismas órdenes, posición, stops, estado y avisos que los bots NOISE; solo cambia la decisión, que sale de
    las reglas del bot (custom_rules.decide), las mismas que usa la simulación."""

    def __init__(self, store, broker, notifier, bot_id: str, history_loader=None, session_fn=None, rules_loader=None):
        self.bot_id = bot_id
        self._rules_loader = rules_loader or (lambda: (get(bot_id) or {}).get("rules"))
        bot = get(bot_id) or {"name": bot_id, "color": PALETTE[0], "rules": self._rules_loader() or {}}
        super().__init__(store, broker, notifier, history_loader=history_loader, spec=spec_for(bot), session_fn=session_fn)
        self._days: dict = {}
        self._tp_checked = self._work_checked = 0.0
        self.working = self._load_working()      # orden límite de compra puesta, esperando a que entre
        for tr in store.open_trades():           # de un día para otro: se ve en el panel aunque la bolsa esté cerrada
            if tr["bot"] == self.name and self._overnight(tr["id"]) and (tr["kind"] == "virtual") == self.virtual:
                self.position = {"id": tr["id"], "etf": tr["contract"], "side": tr["side"], "qty": tr["qty"], "buy": tr["buy_price"],
                                 "time": datetime.fromisoformat(tr["buy_time"]), "und": tr["und_buy"], "bid": 0.0, "ask": 0.0,
                                 "peak": tr["buy_price"], "virtual": self.virtual}
                self._load_state(self.position)

    @property
    def name(self) -> str:  # si se cambia en el panel, el bot en marcha se entera (su historial se renombra con él)
        return (get(self.bot_id) or {}).get("name") or self._name

    @name.setter
    def name(self, v: str) -> None:
        self._name = v

    @property
    def rules(self) -> dict:
        return CR.validate(self._rules_loader() or {})

    @property
    def cfg(self) -> CR.Protect:  # lo que NoiseTrader necesita: stop, take profit, trailing, tamaño, historia...
        return CR.Protect(self.rules)

    @property
    def etfs(self) -> tuple[str, str]:
        r = self.rules
        return CR.UNDERLYINGS[r["und"]]["pairs"][r["leverage"]]

    @property
    def active(self) -> bool:
        bot = get(self.bot_id)
        return super().active and bool(bot and bot.get("active") and not bot.get("archived"))

    def _trade_labels(self, side: str, label: str) -> tuple[str, str]:
        return self.name, f"Regla {'de compra' if side == 'CALL' else 'a la baja'} ({label})"

    # ------------------------------------------------------------------ salidas finas (stop por ATR, a precio de compra, venta parcial)
    def _daily_ctx(self, rules: dict, day):
        try:
            dd = CR.daily_data(rules) if any(CR.daily_needs(rules)) else None
        except Exception as e:  # noqa: BLE001
            log.warning("%s: velas diarias no disponibles (%s)", self.name, e)
            dd = None
        return CR.DailyCtx(day, dd.get("und"), self.prev_close, dd.get("mkt"), dd.get("pre")) if dd else None

    def _entry_stop_pct(self, cfg) -> float:
        rules = self.rules
        return CR.entry_stop_pct(rules, self._daily_ctx(rules, self.day) if rules["protect"].get("stop_mode") == "atr" else None)

    def _tick_reason(self, p: dict, now: datetime, close_t: datetime) -> str | None:
        rules = self.rules
        was_be = bool(p.get("be"))
        left = 9999.0 if self._carry(p, now.date(), rules) else (close_t - now).total_seconds() / 60
        r = CR.exit_check(CR.Protect(rules), rules, p, p["bid"], self._held_min(p, now), left)
        if r == "PARTIAL":
            self._partial(rules, now)
            return None
        if p.get("be") and not was_be and not r:
            self._replace_server_stop(now)  # stop movido a precio de compra: también en Alpaca
        return r

    # ------------------------------------------------------------------ de un día para otro
    def _overnight(self, tid) -> bool:
        return self.store.get_meta(f"overnight_{tid}") == "1"

    def _span(self, d0, d1) -> tuple[int, list[int]]:
        """(sesiones después de d0 hasta d1 incluido, minutos de las sesiones de en medio y de la de d0)."""
        key = (d0, d1)
        if key not in self._days:
            from .noise import market_calendar
            try:
                cal = market_calendar(d0, d1)
            except Exception:  # noqa: BLE001
                cal = {}
            days = sorted(d for d in cal if d0 <= d <= d1)
            if not days or days[-1] != d1:  # sin calendario: días de lunes a viernes
                days = [d0 + timedelta(days=i) for i in range((d1 - d0).days + 1) if (d0 + timedelta(days=i)).weekday() < 5]
            self._days = {key: (sum(d > d0 for d in days), [cal.get(d, 390) for d in days if d < d1])}
        return self._days[key]

    def _held_days(self, p: dict, day) -> int:
        return self._span(p["time"].date(), day)[0] if p["time"].date() < day else 0

    def _held_min(self, p: dict, now: datetime) -> float:
        """Minutos de bolsa abierta desde la compra (la noche no cuenta)."""
        if p["time"].date() >= now.date():
            return (now - p["time"]).total_seconds() / 60
        since_open = lambda t: (t - datetime.combine(t.date(), time(9, 30), t.tzinfo)).total_seconds() / 60  # noqa: E731
        lens = self._span(p["time"].date(), now.date())[1]
        return max(0.0, sum(lens) - since_open(p["time"])) + max(0.0, since_open(now))

    def _carry(self, p: dict, day, rules: dict | None = None) -> bool:
        return CR.may_carry(rules or self.rules, self._held_days(p, day))

    def _keeps(self, tr: dict) -> bool:
        return super()._keeps(tr) or self._overnight(tr["id"])

    def _sell_at(self, close_dt: datetime, now: datetime, cfg):
        return None if self._carry(self.position, now.date()) else super()._sell_at(close_dt, now, cfg)

    def flatten(self, reason: str, now: datetime) -> None:
        self._cancel_working(now)
        if reason == "End of day" and self.position and self._carry(self.position, now.date()):
            self._save_state(self.position)
            return
        super().flatten(reason, now)

    # ------------------------------------------------------------------ estado de la operación (sobrevive a un reinicio)
    STATE_KEYS = ("peak", "be", "partial_done", "stop_pct")

    def _save_state(self, p: dict) -> None:
        s = json.dumps({k: p[k] for k in self.STATE_KEYS if p.get(k) is not None})
        if p.get("_state") != s:
            p["_state"] = s
            self.store.set_meta(f"pos_{p['id']}", s)

    def _load_state(self, p: dict) -> None:
        try:
            d = json.loads(self.store.get_meta(f"pos_{p['id']}") or "{}")
        except ValueError:
            d = {}
        p.update({k: d[k] for k in self.STATE_KEYS if k in d})

    def _restore(self) -> None:
        if self.position and self._overnight(self.position["id"]):
            self.position = None
        for tr in self.store.open_trades():
            if tr["bot"] == self.name and not self.virtual:
                self._tp_already_sold(tr)
        super()._restore()
        if self.position and not self.position.get("tp_order"):
            self._place_tp(None)

    def _restored(self, p: dict, tr: dict) -> None:
        self._load_state(p)

    def _after_open(self, now: datetime) -> None:
        p, rules = self.position, self.rules
        if rules["protect"].get("overnight"):
            self.store.set_meta(f"overnight_{p['id']}", "1")
        self._save_state(p)
        self._place_tp(now)

    # ------------------------------------------------------------------ objetivo con orden límite de venta
    def _place_tp(self, now: datetime | None) -> None:
        """Deja puesta la venta al precio objetivo. No se puede tener a la vez que el stop de Alpaca (las acciones están
        reservadas): si está el stop, manda el stop y el objetivo lo vigila el programa."""
        p = self.position
        tp = CR.tp_price(self.rules, p["buy"]) if p else None
        if not tp or p.get("virtual") or p.get("stop_order") or not hasattr(self.broker, "place_limit"):
            return
        try:
            p["tp_order"] = self.broker.place_limit(p["etf"], p["qty"], "sell", tp)
            self.store.set_meta(f"tp_{p['id']}", p["tp_order"])
        except Exception as e:  # noqa: BLE001  el programa lo vigila igual
            p["tp_order"] = None
            log.warning("%s: Alpaca no aceptó la orden límite de venta: %s", self.name, e)

    def _split(self, p: dict, part: float, price: float, order_id: str, reason: str, now: datetime) -> dict:
        """Se ha vendido una parte: la operación se parte en dos (la vendida, cerrada, y el resto, abierta)."""
        old = self.store.trade(p["id"])
        rest = round(p["qty"] - part, 4)
        day = {"day": now.date().isoformat()} if p["time"].date() != now.date() else {}
        self.store.close_trade(p["id"], {**day, "qty": part, "sell_time": now.isoformat(), "sell_price": price,
                                         "held_s": (now - p["time"]).total_seconds(), "exit_reason": reason,
                                         "pnl": round((price - p["buy"]) * part, 2), "pnl_pct": price / p["buy"] - 1,
                                         "und_sell": self.last_und or None, "sell_order": order_id})
        keep = {k: old[k] for k in ("bot", "side", "strategy", "signal", "signal_key", "kind", "marker", "contract",
                                    "strike", "expiry", "buy_time", "buy_price", "und_buy", "vwap", "buy_order", "day",
                                    "spread_buy", "slip_buy")}
        new_id = self.store.open_trade({**keep, "qty": rest})
        if self._overnight(old["id"]):
            self.store.set_meta(f"overnight_{new_id}", "1")
        p.update(id=new_id, qty=rest)
        p.pop("_state", None)
        self._save_state(p)
        return old

    def _tp_already_sold(self, tr: dict) -> None:
        """La venta al objetivo entró (entera o en parte) con el programa apagado: se apunta con su precio."""
        oid = self.store.get_meta(f"tp_{tr['id']}")
        if not oid:
            return
        try:
            st = self.broker.cancel_stop(oid)  # si sigue viva se quita: se vuelve a poner con lo que quede
        except Exception:  # noqa: BLE001
            return
        self.store.set_meta(f"tp_{tr['id']}", "")
        f = min(st.get("filled_qty") or 0.0, tr["qty"])
        if f <= 0 or not st.get("price"):
            return
        now = datetime.now(config.ET)
        p = {"id": tr["id"], "etf": tr["contract"], "qty": tr["qty"], "buy": tr["buy_price"], "time": datetime.fromisoformat(tr["buy_time"])}
        if tr["qty"] - f < 1e-4:
            self.store.close_trade(tr["id"], {"sell_time": now.isoformat(), "sell_price": st["price"], "exit_reason": "Take profit",
                                              "pnl": round((st["price"] - p["buy"]) * tr["qty"], 2), "pnl_pct": st["price"] / p["buy"] - 1, "sell_order": oid})
        else:
            self._load_state(p)
            self._split(p, f, st["price"], oid, "Take profit", now)
        self.alert(f"{self.name}: la orden límite vendió {f:g} {tr['contract']} a ${st['price']:.2f} con el programa apagado.", now)

    def _release_orders(self, p: dict, now: datetime, bid: float, ask: float) -> bool:
        oid = p.get("tp_order")
        if not oid or p.get("virtual"):
            return True
        try:
            st = self.broker.cancel_stop(oid)
        except Exception as e:  # noqa: BLE001
            log.warning("%s: no pude quitar la orden límite de venta: %s", self.name, e)
            return False
        if st["status"] == "filled":
            self._record_close(p, st["price"] or bid, oid, "Take profit", now, bid, ask)
            return False
        if st["status"] not in FINAL:
            return False  # sigue viva: se reintenta en el próximo precio
        p["tp_order"] = None
        self.store.set_meta(f"tp_{p['id']}", "")
        f = st.get("filled_qty") or 0.0
        if f > 0 and st.get("price"):
            if p["qty"] - f < 1e-4:
                self._record_close(p, st["price"], oid, "Take profit", now, bid, ask)
                return False
            self._split(p, f, st["price"], oid, "Take profit", now)
        return True

    # ------------------------------------------------------------------ entrada con orden límite
    def _load_working(self) -> dict | None:
        try:
            w = json.loads(self.store.get_meta("working") or "null")
        except ValueError:
            return None
        return {**w, "recover": True} if isinstance(w, dict) and w.get("sym") else None

    def _set_working(self, w: dict | None) -> None:
        self.working = w
        self.store.set_meta("working", json.dumps({k: v for k, v in w.items() if k != "recover"}) if w else "")

    def _open_limit(self, side: str, und: float, now: datetime, label: str, prot, rules: dict) -> None:
        """Deja puesta una compra límite por debajo del precio; on_tick mira si entra y la quita a tiempo."""
        en = rules["entry"]
        plan = self._plan(side, now, label, prot, discount=en["limit_pct"])
        if not plan:
            return
        sym, bid, ask, qty, price = plan
        w = {"sym": sym, "side": side, "qty": qty, "price": price, "und": und, "label": label, "day": now.date().isoformat(),
             "until": (now + timedelta(minutes=en["max_wait"])).isoformat(), "virtual": self.virtual, "order": None, "seen": None}
        if not self.virtual:
            try:
                w["order"] = self.broker.place_limit(sym, qty, "buy", price)
            except Exception as e:  # noqa: BLE001
                self.alert(f"{self.name}: Alpaca rechazó la orden límite de {sym} ({str(e)[:150]}).", now)
                self._log(now, label, side, "order error")
                return
        self._set_working(w)
        self._log(now, label, side, f"limit order at {price:.2f} ({en['max_wait']} min max)")

    def _cancel_working(self, now: datetime) -> None:
        if self.working:
            self.working["recover"] = True
            self._poll_working(now, None)

    def _poll_working(self, now: datetime, close_t: datetime | None) -> None:
        w = self.working
        if not w:
            return
        prot = CR.Protect(self.rules)
        late = (bool(w.get("recover")) or now >= datetime.fromisoformat(w["until"]) or w["day"] != now.date().isoformat()
                or not self.active or bool(self.position)
                or (close_t is not None and close_t - now <= timedelta(minutes=prot.close_before_min + 1)))
        q = self.broker.quote(w["sym"])
        bid, ask = q if q else (w["price"], w["price"])
        if w["virtual"]:
            if q and not late and ask <= w["price"]:
                self._set_working(None)
                self._opened(w["side"], w["sym"], min(ask, w["price"]), w["qty"], "virtual", bid, ask, w["und"], now, w["label"] + " (límite)", prot)
            elif late:
                self._set_working(None)
                self._log(now, w["label"], w["side"], "limit order not filled")
            return
        try:
            st = self.broker.order_state(w["order"])
            if st["status"] not in FINAL and st["filled_qty"] > 0 and not late:
                w["seen"] = w["seen"] or now.isoformat()  # ha entrado una parte: se espera un poco al resto
                late = now - datetime.fromisoformat(w["seen"]) > timedelta(seconds=10)
            if st["status"] not in FINAL and late:
                st = self.broker.cancel_stop(w["order"])
        except Exception as e:  # noqa: BLE001
            log.warning("%s: no pude mirar la orden límite: %s", self.name, e)
            return
        if st["status"] not in FINAL:
            return
        self._set_working(None)
        if st["filled_qty"] > 0 and st["price"]:
            if self.position:  # no debería pasar: ya había otra operación
                self.alert(f"{self.name}: entró una orden límite de {w['sym']} con otra operación abierta. Revísalo en Alpaca.", now)
                return
            self._opened(w["side"], w["sym"], st["price"], st["filled_qty"], w["order"], bid, ask, w["und"], now, w["label"] + " (límite)", prot)
        else:
            self._log(now, w["label"], w["side"], "limit order not filled")

    def on_tick(self, now: datetime, close_t: datetime) -> None:
        import time as _t
        if self.working and _t.monotonic() - self._work_checked > 1.5:
            self._work_checked = _t.monotonic()
            self._poll_working(now, close_t)
        p = self.position
        if p and p.get("tp_order") and _t.monotonic() - self._tp_checked > 5:  # ¿entró ya la venta al objetivo?
            self._tp_checked = _t.monotonic()
            try:
                st = self.broker.order_state(p["tp_order"])
            except Exception:  # noqa: BLE001
                st = None
            if st and st["status"] == "filled":
                self._record_close(p, st["price"] or CR.tp_price(self.rules, p["buy"]) or p["bid"], p["tp_order"], "Take profit", now, p["bid"], p["ask"])
                return
            if st and st["status"] in FINAL:  # caducada o rechazada: lo vigila el programa
                self._release_orders(p, now, p["bid"], p["ask"])
        super().on_tick(now, close_t)
        p = self.position
        if p:
            peak, was = p.get("peak") or 0, p.get("_peak_saved") or 0
            if p.get("be") or p.get("partial_done") or p.get("stop_pct") is not None or peak:
                if peak > was * 1.002 or {k: p.get(k) for k in ("be", "partial_done", "stop_pct")} != p.get("_flags"):
                    p["_peak_saved"], p["_flags"] = peak, {k: p.get(k) for k in ("be", "partial_done", "stop_pct")}
                    self._save_state(p)

    def _cancel_server_stop(self, p: dict) -> bool:
        """Quita el stop de Alpaca antes de vender una parte o moverlo. False si no se pudo (se reintenta)."""
        if not p.get("stop_order") or p.get("virtual"):
            return True
        try:
            st = self.broker.cancel_stop(p["stop_order"])
        except Exception:  # noqa: BLE001
            return False
        if st["status"] == "filled":
            return False  # ya vendió todo: lo detecta on_tick en la siguiente vuelta
        p["stop_order"] = None
        self.store.set_meta(f"stop_{p['id']}", "")
        return True

    def _replace_server_stop(self, now: datetime) -> None:
        p = self.position
        if p and p.get("stop_order") and self._cancel_server_stop(p):
            self._place_server_stop(self.cfg, now)

    def _part(self, p: dict, frac: float) -> float:
        part = CR.partial_qty(p["qty"], frac, p["bid"])
        if getattr(self.ob, "whole_shares", False):
            part = float(int(part))
            return part if part and p["qty"] - part >= 1 else 0.0
        return part

    def _partial(self, rules: dict, now: datetime) -> None:
        """Vende una parte con ganancia: la operación se parte en dos (la vendida, cerrada, y el resto, abierta)."""
        p = self.position
        pr = rules["protect"]
        part = self._part(p, pr["partial_frac"])
        if not part:
            p["partial_done"] = True
            return
        if not self._cancel_server_stop(p):
            return
        bid, ask = p["bid"], p["ask"] or p["bid"]
        if not self._release_orders(p, now, bid, ask):
            return
        part = self._part(p, pr["partial_frac"])  # la orden límite pudo vender algo mientras tanto
        if not part:
            p["partial_done"] = True
            return
        try:
            fill = self.ob.sell(p["etf"], part, bid, ask, urgent=True) if not p.get("virtual") else (bid, "virtual")
        except Exception as e:  # noqa: BLE001
            log.warning("%s: venta parcial de %s falló: %s", self.name, p["etf"], e)
            fill = None
        if not fill:
            self._place_server_stop(self.cfg, now)
            self._place_tp(now)
            return
        price, order_id = fill
        p["partial_done"] = True
        if pr.get("be_after_partial"):
            p["be"] = True
        old = self._split(p, part, price, order_id, "Partial take profit", now)
        log.info("%s PARTIAL SELL %s× %s @ %.2f", self.name, part, p["etf"], price)
        self.tg.send(tg_msg_sold(self.store.trade(old["id"]), now))
        self._place_server_stop(self.cfg, now)
        self._place_tp(now)
        self.publish_status(now)

    # ------------------------------------------------------------------ señales de TradingView
    def process_commands(self, now: datetime, can_trade: bool = True) -> None:
        if self.working and any(c["cmd"] in ("flatten", "close") for c in self.store.pending_commands()):
            self._cancel_working(now)
        for c in self.store.pending_commands():
            if c["cmd"] != "signal":
                continue
            try:
                target = json.loads(c["arg"] or "{}").get("target")
            except ValueError:
                target = None
            result = self._apply_signal(target, now, can_trade)
            self.store.finish_command(c["id"], result)
            self.store.event("desk", "signal", f"TradingView → {target}: {result}", now)
            self._log(now, "TradingView", None, f"signal {target}: {result}")
        super().process_commands(now, can_trade)

    def _apply_signal(self, target: str | None, now: datetime, can_trade: bool) -> str:
        if target not in ("long", "short", "flat"):
            return "señal no válida"
        if not can_trade:
            return "mercado cerrado: señal ignorada"
        p = self.position
        cur = None if not p else ("long" if p["side"] == "CALL" else "short")
        if target == cur:
            return "ya tenía esa posición"
        if self.working:
            self._cancel_working(now)
        if p:
            if not self.close("Signal", now):
                return "no se pudo vender: se reintentará con la próxima señal"
        if target == "flat":
            return "cerrado" if p else "no había posición"
        prot = CR.Protect(self.rules)
        close_dt = datetime.combine(now.date(), time(9, 30), now.tzinfo) + timedelta(minutes=self.session_min)
        if close_dt - now <= timedelta(minutes=prot.close_before_min + 1):
            return "entradas cerradas (final del día)"
        if not self.active:
            return "bot apagado o en pausa"
        side = "CALL" if target == "long" else "PUT"
        if side == "PUT" and not self.etfs[1]:
            return "este mercado no tiene ETF inverso: solo compras"
        if self.rules["entry"]["mode"] == "limit":
            if not self.working:
                self._open_limit(side, self.last_und or 0.0, now, "TradingView", prot, self.rules)
            return "orden límite puesta" if self.working else "no se pudo poner la orden límite (ver decisiones)"
        self._open(side, self.last_und or 0.0, now, "TradingView", prot)
        return "abierto" if self.position else "no se pudo abrir (ver decisiones)"

    def on_bars(self, warm: list, today_bars: list, now: datetime, entries_open: bool = True) -> None:
        if not today_bars or self.prev_close is None:
            return
        rules = self.rules
        if rules.get("source") == "webhook":  # decide TradingView: aquí solo se sigue el precio
            self.last_und = today_bars[-1].c
            self._today = today_bars
            return
        prot = CR.Protect(rules)
        times_mode = rules["eval"]["mode"] == "times"
        self.last_und = today_bars[-1].c
        self._today = today_bars
        kmin = lambda b: (b.t.hour - 9) * 60 + b.t.minute - 30  # noqa: E731
        k_last = kmin(today_bars[-1])
        by_k = {kmin(b): b for b in today_bars}
        c, h, l, v, last = [], [], [], [], None
        for k in range(k_last + 1):  # minutos sin operaciones en el feed: último precio, volumen 0
            b = by_k.get(k)
            if b:
                c.append(b.c), h.append(b.h), l.append(b.l), v.append(b.v)
                last = b.c
            else:
                x = last if last is not None else today_bars[0].o
                c.append(x), h.append(x), l.append(x), v.append(0.0)
        op = today_bars[0].o
        try:  # días anteriores (velas diarias en caché) si las reglas los usan
            dd = CR.daily_data(rules) if any(CR.daily_needs(rules)) else None
        except Exception as e:  # noqa: BLE001
            log.warning("%s: velas diarias no disponibles (%s)", self.name, e)
            dd = None
        dctx = CR.DailyCtx(now.date(), dd.get("und"), self.prev_close, dd.get("mkt"), dd.get("pre")) if dd else None
        ctx = CR.DayCtx(now.date(), c, h, l, v, [b.c for b in warm][-400:], op, self.prev_close, self.hist,
                        tf=rules.get("timeframe", 1), dctx=dctx)
        pend = getattr(self, "pending", None)
        if pend and pend.get("day") != now.date():
            pend = self.pending = None
        if pend and not self.position:  # entrada con retroceso pendiente: se mira en cada vela nueva
            close_dt = datetime.combine(now.date(), time(9, 30), now.tzinfo) + timedelta(minutes=self.session_min)
            if k_last > pend["until"] or close_dt - now <= timedelta(minutes=prot.close_before_min + 1):
                self._log(now, pend["label"], pend["side"], "skipped: no pullback in time")
                self.pending = None
            elif CR.pullback_hit(rules, ctx, k_last, pend["side"], c[k_last]):
                self.pending = None
                if self.active:
                    self._open(pend["side"], c[k_last], now, pend["label"] + " (retroceso)", prot)
        for m in CR.eval_minutes(rules, self.session_min):
            mark_t = datetime.combine(now.date(), time(9, 30), now.tzinfo) + timedelta(minutes=m)
            if m in self.done_marks or now < mark_t or (k_last < m - 1 and now < mark_t + timedelta(seconds=60)):
                continue
            self.done_marks.add(m)
            if now - mark_t > timedelta(minutes=3):  # arranque a media sesión: no decidir tarde
                continue
            i = min(m - 1, k_last)
            label = label_of(m)
            pinfo = None
            p = self.position
            if p:
                bid = p.get("bid") or p["buy"]
                pinfo = {"side": p["side"], "gain_pct": bid / p["buy"] - 1, "minutes": self._held_min(p, now)}
            state = {"trades": self.trades_today, "stopped": self.stopped_today, "last_exit_min": self.last_exit_min}
            close_dt = datetime.combine(now.date(), time(9, 30), now.tzinfo) + timedelta(minutes=self.session_min)
            for act, arg in CR.decide(rules, ctx, i, pinfo, state):
                side = p["side"] if p else None
                if act == "close":
                    self.close(arg, now)
                    self._log(now, label, side, f"closed ({arg})")
                elif act == "hold":
                    if times_mode:
                        self._log(now, label, side, "holding")
                elif act == "idle":
                    if times_mode:
                        self._log(now, label, None, f"idle: {arg}")
                elif act == "skip":
                    self._log(now, label, None, f"skipped: {arg}")
                elif act == "open":
                    if self.position:
                        self._log(now, label, arg, "already in a trade")
                    elif close_dt - now <= timedelta(minutes=prot.close_before_min + 1):
                        self._log(now, label, arg, "entries closed (end of day)")
                    elif not self.active:
                        self._log(now, label, arg, "desk paused")
                    elif rules["entry"]["mode"] == "limit":
                        if not self.working:
                            self._open_limit(arg, c[i], now, label, prot, rules)
                    elif (rules.get("entry") or {}).get("mode") == "pullback":
                        if not getattr(self, "pending", None):
                            self.pending = {"side": arg, "until": i + rules["entry"]["max_wait"], "label": label,
                                            "day": now.date()}
                            self._log(now, label, arg, f"waiting for pullback ({rules['entry']['max_wait']} min max)")
                    else:
                        self._open(arg, c[i], now, label, prot)
