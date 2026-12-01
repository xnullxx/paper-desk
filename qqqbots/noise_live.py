"""Bots de zona de ruido en vivo (Alpaca paper). Qué bots hay y su configuración por defecto: strategies.py.

Las reglas están en noise_rules.py (las mismas que usa la simulación) y lo que se cambie en Ajustes del panel se
guarda en la base de cada bot (meta "noise_cfg"). En cada comprobación mira el cierre de ese minuto del índice y su
zona normal del día:
      techo = max(apertura, cierre de ayer) × (1 + σ)   suelo = min(apertura, cierre de ayer) × (1 − σ)
  σ = movimiento medio desde la apertura hasta esa hora en los últimos N días (velas históricas).
Por encima del techo compra el ETF alcista; por debajo del suelo, el inverso (fracciones). Siempre vende antes del
cierre; antes, si salta un stop u otra salida configurada. Capital: el inicial más todo lo ganado o perdido hasta
ayer si "reinvertir" está activo.
"""
from __future__ import annotations

import json
import logging
import math
import time as _time
from datetime import date, datetime, time, timedelta

from . import config
from . import noise_rules as R
from . import telegram as tg
from .telegram import fmt_qty
from .noise import Day
from .strategies import bot_specs

log = logging.getLogger("qqqbots")

# Un bot por entrada: señales del índice, compras con su ETF alcista / inverso. Clave = modo del panel y base.
SPECS = bot_specs()
FIRST = next(iter(SPECS))


def default_cfg(spec: dict) -> R.NoiseConfig:
    return R.NoiseConfig.from_dict(spec.get("config"))


def describe(spec: dict | None = None, cfg: R.NoiseConfig | None = None) -> str:
    spec = spec or SPECS[FIRST]
    cfg = cfg or default_cfg(spec)
    bull, bear = spec["pairs"].get(cfg.leverage, (spec["bull"], spec["bear"]))
    return R.describe(cfg, bull, bear, spec["und"])


def days_from_bars(bars) -> list[Day]:
    """Velas de 1 min (Bar) -> días (Day) por minuto desde las 9:30, como en la simulación."""
    by: dict[date, Day] = {}
    for b in bars:
        k = (b.t.hour - 9) * 60 + b.t.minute - 30
        if not 0 <= k < 390:
            continue
        d = by.setdefault(b.t.date(), Day(b.t.date(), 390))
        d.o[k], d.h[k], d.l[k], d.c[k], d.v[k] = b.o, b.h, b.l, b.c, b.v
    from .noise import session_lengths
    session_lengths(by)  # días de cierre anticipado: solo hasta las 13:00 (calendario oficial)
    return [by[d] for d in sorted(by)]


def label_of(m: int) -> str:
    return f"{9 + (30 + m) // 60}:{(30 + m) % 60:02d}"


class VirtualBroker:
    """Modo "solo avisar": las mismas decisiones, al precio de la cotización real, sin enviar ninguna orden."""

    def __init__(self, real, store, bot: str):
        self.real, self.store, self.bot = real, store, bot

    def quote(self, sym):
        return self.real.quote(sym)

    def buy(self, sym, qty, bid, ask):
        return ask, qty, "virtual"

    def sell(self, sym, qty, bid, ask, urgent=True):
        return bid, "virtual"

    def _held(self) -> dict:
        out: dict = {}
        for t in self.store.open_trades():
            if t["bot"] == self.bot and t["kind"] == "virtual":
                out[t["contract"]] = out.get(t["contract"], 0) + (t["qty"] or 0)
        return out

    def has_position(self, sym):
        return self._held().get(sym, 0)

    def positions(self, symbols):
        return {k: v for k, v in self._held().items() if k in set(symbols)}


class NoiseTrader:
    def __init__(self, store, broker, notifier: tg.Telegram, history_loader=None, spec: dict | None = None,
                 session_fn=None):
        from .noise import market_calendar
        self.session_fn = session_fn or (lambda d: market_calendar(d, d).get(d, 390))
        self.store, self.broker, self.tg = store, broker, notifier
        self.spec = spec or SPECS[FIRST]
        self.name, self.color, self.und = self.spec["name"], self.spec["color"], self.spec["und"]
        self.last_und = 0.0
        self.load_history = history_loader or (lambda today, n=60: _load_history(today, self.und, n))
        self.day: date | None = None
        self.hist: list[Day] = []
        self.prev_closes: list[float] = []
        self.prev_close: float | None = None
        self.capital = 0.0
        self.session_min = 390
        self.position: dict | None = None
        self.done_marks: set[int] = set()
        self.last_zone: dict | None = None
        self.last_signal: str | None = None
        self.blocked: str | None = None
        self.sides: set | None = None
        self.day_note: str | None = None
        self.trades_today = 0
        self.stopped_today = False
        self.last_exit_min: float | None = None
        self._sell_alerted = False
        self.zones: list[dict] = []  # zona de cada comprobación de hoy (para el gráfico del panel)
        # los pone el programa principal (engine): límites de toda la cuenta y stop dentro de Alpaca
        self.risk_gate = None                    # (bot, coste) -> motivo para no abrir, o None
        self.server_stops = lambda: False        # ¿dejar también el stop puesto en Alpaca?
        self._stop_alerted = False
        self._stop_checked = 0.0

    # ------------------------------------------------------------------ ajustes
    @property
    def cfg(self) -> R.NoiseConfig:
        return R.load(self.store, self.spec.get("config"))

    @property
    def etfs(self) -> tuple[str, str]:
        return self.spec["pairs"].get(self.cfg.leverage, (self.spec["bull"], self.spec["bear"]))

    @property
    def ds(self) -> config.DeskSettings:
        return self.store.get_desk()

    @property
    def active(self) -> bool:
        return not self.ds.paused

    @property
    def virtual(self) -> bool:
        return bool(getattr(self.ds, "signals_only", False))

    @property
    def ob(self):
        """El broker de las órdenes: el de verdad, o uno virtual en modo "solo avisar"."""
        return VirtualBroker(self.broker, self.store, self.name) if self.virtual else self.broker

    def equity(self) -> float:
        ds = self.ds
        if not ds.compound:
            return float(ds.capital)
        from .limits import realized  # lo ganado en "solo avisar" no es dinero: no cuenta al operar (ni al revés)
        return round(float(ds.capital) + realized(self.store, self.name, virtual=self.virtual), 2)

    def alert(self, text: str, now: datetime | None = None) -> None:
        self.store.event("desk", "alert", text, now)
        log.warning(text)
        self.tg.send(f"⚠️ {text}")

    # ------------------------------------------------------------------ día
    def start_day(self, today: date, now: datetime | None = None) -> None:
        cfg = self.cfg
        self.day = today
        self.done_marks = set()
        self.zones = []
        self.last_zone = self.blocked = self.sides = self.day_note = None
        self._sell_alerted = False
        try:  # minutos de la sesión de hoy (210 si cierra a las 13:00): no decide a la hora del cierre ni después
            self.session_min = self.session_fn(today)
        except Exception:  # noqa: BLE001
            self.session_min = 390
        need = max(cfg.lookback, cfg.trend_ma, cfg.vol_days + 1 if cfg.vol_target else 0, 20)
        try:
            days = [d for d in self.load_history(today, int(need * 1.6) + 15) if d.d < today]
        except TypeError:  # cargadores de prueba con un solo argumento
            days = [d for d in self.load_history(today) if d.d < today]
        self.hist = days[-cfg.lookback:]
        self.prev_closes = [d.last for d in days if d.last]
        self.prev_close = days[-1].last if days else None
        self.capital = self.equity()
        today_tr = [t for t in self.store.trades(today.isoformat(), today.isoformat()) if t["bot"] == self.name]
        self.trades_today = sum((t["buy_time"] or "")[:10] == today.isoformat() for t in today_tr)
        self.stopped_today = any(t["exit_reason"] in ("Stop loss", "Emergency stop") for t in today_tr)
        sells = [datetime.fromisoformat(t["sell_time"]) for t in today_tr if t["sell_time"]]
        self.last_exit_min = ((max(sells) - datetime.combine(today, time(9, 30), max(sells).tzinfo)).total_seconds() / 60
                              if sells else None)
        self._restore()
        log.info("%s: día %s · capital $%.2f · %d días de historia · cierre anterior %s", self.name, today, self.capital,
                 len(self.hist), self.prev_close)

    def _restore(self) -> None:
        for tr in self.store.open_trades():
            if tr["bot"] != self.name:
                continue
            if (tr["kind"] == "virtual") != self.virtual:  # de otro modo (real/virtual): se cierra sin más
                self.store.close_trade(tr["id"], {"exit_reason": "Mode changed", "pnl": 0.0, "pnl_pct": 0.0,
                                                  "sell_time": datetime.now(config.ET).isoformat()})
                continue
            if not self.virtual and self._stop_already_sold(tr):
                continue
            held = self.ob.has_position(tr["contract"])
            qty = min(held, tr["qty"] or 0)
            if qty > 0 and self._keeps(tr):
                self.position = {"id": tr["id"], "etf": tr["contract"], "side": tr["side"], "qty": qty,
                                 "buy": tr["buy_price"], "time": datetime.fromisoformat(tr["buy_time"]),
                                 "und": tr["und_buy"], "bid": 0.0, "ask": 0.0, "peak": tr["buy_price"]}
                self.position["virtual"] = self.virtual
                self._restored(self.position, tr)
                oid = None if self.virtual else self.store.get_meta(f"stop_{tr['id']}")
                try:
                    alive = bool(oid) and self.broker.order_state(oid)["status"] in ("new", "accepted", "held",
                                                                                   "pending_new", "accepted_for_bidding")
                except Exception:  # noqa: BLE001
                    alive = False
                if alive:
                    self.position["stop_order"] = oid
                else:
                    self._place_server_stop(self.cfg, None)
                log.info("%s: recuperada posición %s× %s", self.name, fmt_qty(qty), tr["contract"])
            elif qty > 0:
                self.alert(f"{self.name}: {fmt_qty(qty)} {tr['contract']} del {tr['day']} siguen en Alpaca. Revísalo.")
            else:
                self.store.close_trade(tr["id"], {"exit_reason": "Reconciled (no position at broker)", "pnl": 0.0,
                                                  "pnl_pct": 0.0, "sell_time": datetime.now(config.ET).isoformat()})

    def _stop_already_sold(self, tr: dict) -> bool:
        """El stop que se dejó en Alpaca vendió con el programa apagado: se apunta con su precio de verdad."""
        oid = self.store.get_meta(f"stop_{tr['id']}")
        if not oid:
            return False
        try:
            st = self.broker.order_state(oid)
        except Exception:  # noqa: BLE001
            return False
        if st["status"] != "filled" or not st["price"]:
            return False
        now = datetime.now(config.ET)
        pnl = round((st["price"] - tr["buy_price"]) * tr["qty"], 2)
        self.store.close_trade(tr["id"], {"sell_time": now.isoformat(), "sell_price": st["price"], "exit_reason": "Stop loss",
                                          "pnl": pnl, "pnl_pct": st["price"] / tr["buy_price"] - 1, "sell_order": oid})
        self.store.set_meta(f"stop_{tr['id']}", "")
        if self.position and self.position["id"] == tr["id"]:
            self.position = None
        self.stopped_today = self.stopped_today or tr["day"] == (self.day.isoformat() if self.day else None)
        self.alert(f"{self.name}: el stop puesto en Alpaca vendió {fmt_qty(tr['qty'])} {tr['contract']} a ${st['price']:.2f} "
                   f"con el programa apagado ({pnl:+.2f} $).", now)
        return True

    # ------------------------------------------------------------------ velas de hoy: decisiones
    def on_bars(self, warm: list, today_bars: list, now: datetime, entries_open: bool = True) -> None:
        """Llamar con cada vela nueva cerrada. Decide en las horas de comprobación."""
        if not today_bars or self.prev_close is None:
            return
        cfg = self.cfg
        self.last_und = today_bars[-1].c
        self._today = today_bars
        op = today_bars[0].o
        if self.sides is None:
            self.sides, self.day_note = R.day_sides(cfg, op, self.prev_close, self.prev_closes)
            if self.etfs[1] is None:  # sin ETF inverso: solo compras
                self.sides.discard("PUT")
        if not self.zones:
            self._plan_zones(op, now.date(), cfg)
        kmin = lambda b: (b.t.hour - 9) * 60 + b.t.minute - 30  # noqa: E731
        k_last = kmin(today_bars[-1])
        for m in cfg.marks(self.session_min):
            k = m - 1
            mark_t = datetime.combine(now.date(), time(9, 30), now.tzinfo) + timedelta(minutes=m)
            # espera a la vela que cierra en la hora de comprobación; si en ese minuto no hubo operaciones en el
            # feed gratuito, decide al minuto siguiente con la última vela que haya
            if m in self.done_marks or now < mark_t or (k_last < k and now < mark_t + timedelta(seconds=60)):
                continue
            self.done_marks.add(m)
            upto = [b for b in today_bars if kmin(b) <= k]
            if not upto or now - mark_t > timedelta(minutes=3):  # arranque a media sesión: no decidir tarde
                continue
            px = upto[-1].c
            label = label_of(m)
            z = R.zone(self.hist, k, op, self.prev_close, cfg)
            if not z:
                self._log(now, label, None, f"no history ({len(self.hist)} days)")
                continue
            lb, ub, sigma = z
            vw = _vwap(upto)
            self.last_zone = {"time": label, "low": round(lb, 2), "high": round(ub, 2), "price": px,
                              "sigma": round(sigma, 5), "vwap": round(vw, 2) if vw else None}
            pos_side = self.position["side"] if self.position else None
            acts = R.at_check(cfg, pos_side, px, lb, ub, vw, self.sides or set(), self.trades_today, self.stopped_today)
            logged = False
            for act, arg in acts:
                if act == "hold":
                    brk = "CALL" if px > ub else "PUT" if px < lb else None
                    self._log(now, label, brk, "already in a trade" if brk else f"holding (inside zone {lb:.2f}–{ub:.2f})")
                    logged = True
                elif act == "inside":
                    if not logged:
                        self._log(now, label, None, f"inside zone ({lb:.2f}–{ub:.2f})")
                    logged = True
                elif act == "close":
                    self.close(arg, now)
                    self._log(now, label, pos_side, f"closed ({arg})")
                    logged = True
                elif act == "skip":
                    note = self.day_note or arg
                    self._log(now, label, "CALL" if px > ub else "PUT", f"skipped: {note}")
                    logged = True
                elif act == "open":
                    self.last_signal = f"Noise breakout {arg} @ {label}"
                    close_dt = datetime.combine(now.date(), time(9, 30), now.tzinfo) + timedelta(minutes=self.session_min)
                    if self.position:
                        self._log(now, label, arg, "already in a trade")
                    elif close_dt - now <= timedelta(minutes=cfg.close_before_min + 1):
                        self._log(now, label, arg, "entries closed (end of day)")
                    elif not self.active:
                        self.blocked = f"Noise breakout {arg} skipped: paused"
                        self._log(now, label, arg, "desk paused")
                    else:
                        self._open(arg, px, now, label, cfg)
                    logged = True

    def _plan_zones(self, op: float, day: date, cfg: R.NoiseConfig) -> None:
        """Con la apertura ya conocida, la zona de cada comprobación del día queda fijada: se guarda para el panel."""
        out = []
        for m in cfg.marks(self.session_min):
            z = R.zone(self.hist, m - 1, op, self.prev_close, cfg)
            if z:
                out.append({"time": label_of(m), "minute": m, "low": round(z[0], 2), "high": round(z[1], 2),
                            "sigma": round(z[2], 5)})
        self.zones = out
        self.store.set_meta(f"zones_{day.isoformat()}", json.dumps({"open": op, "prev_close": self.prev_close,
                                                                     "zones": out, "note": self.day_note}))

    def _log(self, now: datetime, label: str, side: str | None, action: str) -> None:
        self.store.log_signal({"ts": now.isoformat(), "day": now.date().isoformat(), "bot": self.name,
                               "signal": f"Noise check {label}", "side": side or "—", "contract": None, "bid": None,
                               "ask": None, "spread_pct": None, "action": action})

    def _trade_labels(self, side: str, label: str) -> tuple[str, str]:
        """(estrategia, señal) que se guardan con la operación."""
        return "Noise breakout", f"Noise breakout {label}"

    def _plan(self, side: str, now: datetime, label: str, cfg, discount: float = 0.0) -> tuple | None:
        """Qué comprar: (ETF, bid, ask, cantidad, precio), o None si no toca (y deja apuntado por qué). `discount`: parte
        por debajo del ask (orden límite)."""
        from .market import vol_fraction

        bull, bear = self.etfs
        sym = bull if side == "CALL" else bear
        if not sym:
            self._log(now, label, side, "skipped: no inverse ETF for this market")
            return None
        q = self.broker.quote(sym)
        if not q:
            self._log(now, label, side, f"no quote for {sym}")
            return None
        bid, ask = q
        price = round(ask * (1 - discount), 2) if discount else ask
        frac = vol_fraction(cfg.size_pct, getattr(cfg, "vol_target", 0.0), cfg.leverage, self.prev_closes,
                            getattr(cfg, "vol_days", 20))
        qty = R.qty_for(self.capital, cfg, price, frac)
        if getattr(self.ob, "whole_shares", False):  # hay brókeres que no admiten fracciones
            qty = float(math.floor(qty))
            if not qty:
                self._log(now, label, side, f"blocked: capital ${self.capital:.2f} below one whole share of {sym} (${price:.2f})")
                return None
        if not qty:
            self._log(now, label, side, f"blocked: capital ${self.capital:.2f} below $1 order")
            return None
        self.opening_side = side  # para saber si otro bot ya tiene la misma apuesta
        why = self.risk_gate(self, qty * price) if self.risk_gate else None
        if why:
            self.blocked = why
            self._log(now, label, side, f"skipped: {why}")
            return None
        return sym, bid, ask, qty, price

    def _open(self, side: str, und: float, now: datetime, label: str, cfg: R.NoiseConfig) -> None:
        plan = self._plan(side, now, label, cfg)
        if not plan:
            return
        sym, bid, ask, qty, _ = plan
        try:
            fill = self.ob.buy(sym, qty, bid, ask)
        except Exception as e:  # noqa: BLE001
            self.alert(f"{self.name}: Alpaca rechazó la compra de {sym} ({str(e)[:150]}).", now)
            self._log(now, label, side, "order error")
            return
        if not fill:
            self._log(now, label, side, "not filled")
            return
        price, filled, order_id = fill
        self._opened(side, sym, price, filled, order_id, bid, ask, und, now, label, cfg)

    def _opened(self, side: str, sym: str, price: float, filled: float, order_id: str, bid: float, ask: float, und: float,
                now: datetime, label: str, cfg) -> None:
        """Apunta una compra que ya ha entrado y deja puestas sus protecciones."""
        vw = _vwap([b for b in self._today if b.t <= now]) if getattr(self, "_today", None) else None
        mid = (bid + ask) / 2
        strategy, signal = self._trade_labels(side, label)
        row = {"bot": self.name, "side": side, "strategy": strategy, "signal": signal,
               "signal_key": "noise", "kind": "virtual" if self.virtual else "trend", "marker": "N", "contract": sym,
               "strike": None, "expiry": None,
               "qty": filled, "buy_time": now.isoformat(), "buy_price": price, "und_buy": und,
               "vwap": vw,
               "buy_order": order_id, "day": now.date().isoformat(),
               "spread_buy": round((ask - bid) / mid, 4) if mid else None, "slip_buy": round(price - mid, 3)}
        tid = self.store.open_trade(row)
        self.position = {"id": tid, "etf": sym, "side": side, "qty": filled, "buy": price, "time": now, "und": und,
                         "bid": bid, "ask": ask, "peak": bid, "virtual": self.virtual}
        self.trades_today += 1
        self.position["stop_pct"] = self._entry_stop_pct(cfg)
        self._place_server_stop(cfg, now)
        self._after_open(now)
        self._log(now, label, side, "traded")
        log.info("%s BUY %s× %s @ %.2f (zona %s)", self.name, fmt_qty(filled), sym, price, self.last_zone)
        self.tg.send(tg.msg_bought(row, now))
        self.publish_status(now)

    # ------------------------------------------------------------------ ganchos para los bots creados
    def _after_open(self, now: datetime) -> None:
        """Recién abierta una operación."""

    def _release_orders(self, p: dict, now: datetime, bid: float, ask: float) -> bool:
        """Quita otras órdenes que tengan reservadas las acciones, antes de vender. False = todavía no se puede vender."""
        return True

    def _keeps(self, tr: dict) -> bool:
        """¿Una operación abierta al empezar el día sigue siendo suya? (las de otro día, no)."""
        return tr["day"] == (self.day.isoformat() if self.day else None)

    def _restored(self, p: dict, tr: dict) -> None:
        """Recién recuperada una operación (al arrancar o al empezar el día)."""

    def _sell_at(self, close_dt: datetime, now: datetime, cfg) -> datetime | None:
        """Hora a la que se venderá hoy pase lo que pase (None = puede quedarse para mañana)."""
        return close_dt - timedelta(minutes=cfg.close_before_min)

    # ------------------------------------------------------------------ comprobaciones de precio (cada ~2 s)
    def on_tick(self, now: datetime, close_t: datetime) -> None:
        p = self.position
        if not p:
            return
        q = self.broker.quote(p["etf"])
        if q:
            p["bid"], p["ask"] = q
        if not p["bid"]:
            return
        p["peak"] = max(p.get("peak") or 0, p["bid"])
        if p.get("stop_order") and _time.monotonic() - self._stop_checked > 15:  # ¿lo vendió ya el stop de Alpaca?
            self._stop_checked = _time.monotonic()
            try:
                st = self.broker.order_state(p["stop_order"])
            except Exception:  # noqa: BLE001
                st = None
            if st and st["status"] == "filled":
                self._record_close(p, st["price"] or p["bid"], p["stop_order"], "Stop loss", now, p["bid"], p["ask"])
                return
        reason = self._tick_reason(p, now, close_t)
        if reason:
            self.close(reason, now)

    def _tick_reason(self, p: dict, now: datetime, close_t: datetime) -> str | None:
        """Motivo para vender ya (stops, objetivo, tiempo, cierre del día) o None. Los bots creados lo amplían."""
        return R.tick_exit(self.cfg, p["buy"], p["bid"], p["peak"], (now - p["time"]).total_seconds() / 60,
                           (close_t - now).total_seconds() / 60)

    def _entry_stop_pct(self, cfg) -> float:
        return cfg.stop_loss

    def close(self, reason: str, now: datetime) -> bool:
        p = self.position
        if not p:
            return False
        q = self.broker.quote(p["etf"])
        bid, ask = q if q else (p["bid"], p["ask"] or p["bid"])
        if p.get("stop_order") and not p.get("virtual"):  # primero quitar el stop de Alpaca (si no, las acciones están "reservadas")
            try:
                st = self.broker.cancel_stop(p["stop_order"])
            except Exception as e:  # noqa: BLE001
                log.warning("%s: no pude cancelar el stop de Alpaca: %s", self.name, e)
                return False
            if st["status"] == "filled":
                self._record_close(p, st["price"] or bid, p["stop_order"], "Stop loss", now, bid, ask)
                return True
            if st["status"] not in ("canceled", "expired", "rejected", "done_for_day"):
                return False  # todavía vivo: se reintenta en el próximo precio
            p["stop_order"] = None
            self.store.set_meta(f"stop_{p['id']}", "")
        if not self._release_orders(p, now, bid, ask):
            return self.position is None
        try:
            fill = (VirtualBroker(self.broker, self.store, self.name) if p.get("virtual") else self.broker).sell(
                p["etf"], p["qty"], bid, ask, urgent=True)
        except Exception as e:  # noqa: BLE001
            log.warning("%s: venta de %s falló: %s", self.name, p["etf"], e)
            fill = None
        if not fill:
            if not self._sell_alerted:
                self._sell_alerted = True
                self.alert(f"{self.name}: no pude vender {fmt_qty(p['qty'])} {p['etf']} ({tg.REASONS.get(reason, reason)}). Lo vuelvo a intentar.", now)
            return False
        price, order_id = fill
        self._record_close(p, price, order_id, reason, now, bid, ask)
        return True

    def _record_close(self, p: dict, price: float, order_id: str, reason: str, now: datetime, bid, ask) -> None:
        pnl = (price - p["buy"]) * p["qty"]
        mid = (bid + ask) / 2 if bid and ask else price
        self.store.close_trade(p["id"], {
            **({"day": now.date().isoformat()} if p["time"].date() != now.date() else {}),  # cuenta el día en que se vende
            "sell_time": now.isoformat(), "sell_price": price, "held_s": (now - p["time"]).total_seconds(),
            "exit_reason": reason, "pnl": round(pnl, 2), "pnl_pct": price / p["buy"] - 1,
            "und_sell": self.last_und or None, "sell_order": order_id,
            "spread_sell": round((ask - bid) / mid, 4) if bid and ask and mid else None,
            "slip_sell": round(mid - price, 3)})
        self.position = None
        self.stopped_today = self.stopped_today or reason == "Stop loss"
        self.last_exit_min = (now - datetime.combine(now.date(), time(9, 30), now.tzinfo)).total_seconds() / 60
        log.info("%s SELL %s× %s @ %.2f %s (%+.2f$)", self.name, fmt_qty(p["qty"]), p["etf"], price, reason, pnl)
        self.tg.send(tg.msg_sold(self.store.trade(p["id"]), now))
        self.publish_status(now)

    def _place_server_stop(self, cfg, now: datetime) -> None:
        """Deja también el stop de pérdida puesto en Alpaca (si está activado): así se ejecuta aunque el programa
        o el ordenador se apaguen. Si Alpaca no lo acepta, avisa una vez y el programa sigue vigilándolo."""
        p = self.position
        sp = p.get("stop_pct", cfg.stop_loss) if p else 0
        if not (p and (sp or p.get("be")) and not p.get("virtual") and self.server_stops() and hasattr(self.broker, "place_stop")
                and not config.is_crypto(p["etf"])):  # Alpaca no admite stops normales en cripto: lo vigila el programa
            return
        stop_px = max(p["buy"] * (1 - sp) if sp else 0.0, p["buy"] if p.get("be") else 0.0)
        try:
            oid = self.broker.place_stop(p["etf"], p["qty"], stop_px)
            p["stop_order"] = oid
            self.store.set_meta(f"stop_{p['id']}", oid)
        except Exception as e:  # noqa: BLE001
            if not self._stop_alerted:
                self._stop_alerted = True
                self.alert(f"{self.name}: Alpaca no aceptó la orden de stop ({str(e)[:120]}). "
                           "El programa sigue vigilando el stop.", now)

    def flatten(self, reason: str, now: datetime) -> None:
        if self.position:
            self.close(reason, now)

    # ------------------------------------------------------------------ órdenes del panel / Telegram
    def process_commands(self, now: datetime, can_trade: bool = True) -> None:
        for c in self.store.pending_commands():
            if c["cmd"] in ("flatten", "close"):
                if not self.position:
                    result = "no open position"
                elif not can_trade:
                    result = "market closed: nothing could be sent"
                else:
                    result = "closed" if self.close("Manual close", now) else "sell failed, retrying"
            else:
                result = f"unknown command {c['cmd']}"
            self.store.finish_command(c["id"], result)
            self.store.event("desk", "cmd", f"{c['cmd']} ({c['src']}): {result}", now)
            self.tg.send(f"🧯 <b>{tg.html.escape(self.name)}</b>: {tg.html.escape(tg.COMMAND_RESULTS.get(result, result))}")

    # ------------------------------------------------------------------ vigilancia y estado
    def reconcile(self) -> None:
        """Solo este bot. El programa usa Bots.reconcile, que suma los de todos (dos bots pueden tener el mismo ETF)."""
        if self.virtual or (self.position and self.position.get("virtual")):
            return
        mine_syms = {s for pair in self.spec["pairs"].values() for s in pair}
        held = self.broker.positions(mine_syms)
        mine = {self.position["etf"]: self.position["qty"]} if self.position else {}
        for sym in set(held) | set(mine):
            if abs(held.get(sym, 0) - mine.get(sym, 0)) > 1e-4:
                self.alert(f"{self.name}: no cuadra la posición de {sym}: en Alpaca hay {held.get(sym, 0):g} y el bot "
                           f"cree que {mine.get(sym, 0):g}. Revísalo en Alpaca.")

    def today_stats(self, day: date | None = None) -> dict:
        d = (day or self.day or datetime.now(config.ET).date()).isoformat()
        tr = [t for t in self.store.trades(d, d) if t["bot"] == self.name and t["status"] == "closed"
              and (t["kind"] == "virtual") == self.virtual]
        return {"pnl": round(sum(t["pnl"] or 0 for t in tr), 2), "trades": len(tr),
                "wins": sum(1 for t in tr if (t["pnl"] or 0) > 0), "losses": sum(1 for t in tr if (t["pnl"] or 0) <= 0)}

    def publish_status(self, now: datetime) -> None:
        cfg = self.cfg
        st = self.today_stats()
        p = self.position
        z = self.last_zone
        if p:
            g = (p["bid"] / p["buy"] - 1) if p["bid"] else 0.0
            text = f"In {p['etf']} · {fmt_qty(p['qty'])} sh · {g * 100:+.2f}%"
        elif not self.active:
            text = "Paused"
        elif z:
            text = f"Flat · {z['time']} zone {z['low']:.2f}–{z['high']:.2f}, {self.und} {z['price']:.2f}"
        else:
            text = "Flat · waiting for the first check"
        pos = None
        if p:
            bid = p["bid"] or p["buy"]
            close_dt = datetime.combine(now.date(), time(9, 30), config.ET) + timedelta(minutes=self.session_min)
            sell_at = self._sell_at(close_dt, now, cfg)
            peak = p.get("peak") or p["buy"]
            pos = {"side": p["side"], "qty": p["qty"], "strike": None, "contract": p["etf"], "expiry": None,
                   "kind": "noise", "signal_key": "noise", "entry": p["buy"], "entry_time": p["time"].isoformat(),
                   "bid": p["bid"], "ask": p["ask"] or None, "peak": peak,
                   "unreal": round((bid - p["buy"]) * p["qty"], 2), "gain_pct": bid / p["buy"] - 1,
                   "levels": {"stop": round(p["buy"] * (1 - cfg.stop_loss), 2) if cfg.stop_loss else None,
                              "target": round(p["buy"] * (1 + cfg.take_profit), 2) if cfg.take_profit else None,
                              "trail": round(peak * (1 - cfg.trailing), 2) if cfg.trailing else None, "lock": None},
                   "time_stop": sell_at.isoformat() if sell_at else None,
                   "time_left_s": max(0, int((sell_at - now).total_seconds())) if sell_at else None,
                   "cost": round(p["buy"] * p["qty"], 2), "instrument": "shares"}
        self.store.set_status(self.name, {
            "bot": self.name, "color": self.color, "text": text, "done": None, **st, "blocked": self.blocked,
            "last_signal": self.last_signal, "position": pos, "setup": [], "zone": z, "zones": self.zones,
            "day": self.day.isoformat() if self.day else None, "und_price": self.last_und or None,
            "day_note": self.day_note, "sides": sorted(self.sides) if self.sides is not None else None,
            "capital": self.capital or self.equity(), "price": z["price"] if z else None, "bar_time": None})

    def summary(self, now: datetime) -> None:
        st = self.today_stats(now.date())
        eq = self.equity()
        self.tg.send(f"📊 <b>{self.name}</b> hoy: {st['trades']} {'operación' if st['trades'] == 1 else 'operaciones'} · <b>{tg.money(st['pnl'])}</b>\n"
                     f"Capital para la próxima sesión: <b>${eq:,.2f}</b>"
                     + (" (reinvierte)" if self.ds.compound else ""))


def _vwap(bars) -> float | None:
    pv = vv = 0.0
    for b in bars:
        if b.v > 0:
            pv += (b.h + b.l + b.c) / 3 * b.v
            vv += b.v
    return pv / vv if vv else None


def _load_history(today: date, symbol: str = "QQQ", cal_days: int = 60) -> list[Day]:
    """Velas de 1 min del índice de los últimos días naturales indicados (SIP histórico; hasta ayer)."""
    from .noise import fetch_bars

    end = today - timedelta(days=1)
    bars = fetch_bars([symbol], today - timedelta(days=cal_days), end)[symbol]
    return days_from_bars(bars)
