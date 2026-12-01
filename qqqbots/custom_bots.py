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
_LOCK = threading.Lock()
_CACHE: dict = {"mtime": None, "data": None}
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
    return [b for b in bots if include_archived or not b.get("archived")]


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
        r = CR.exit_check(CR.Protect(rules), rules, p, p["bid"], (now - p["time"]).total_seconds() / 60,
                          (close_t - now).total_seconds() / 60)
        if r == "PARTIAL":
            self._partial(rules, now)
            return None
        if p.get("be") and not was_be and not r:
            self._replace_server_stop(now)  # stop movido a precio de compra: también en Alpaca
        return r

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

    def _partial(self, rules: dict, now: datetime) -> None:
        """Vende una parte con ganancia: la operación se parte en dos (la vendida, cerrada, y el resto, abierta)."""
        p = self.position
        pr = rules["protect"]
        part = CR.partial_qty(p["qty"], pr["partial_frac"], p["bid"])
        if not part:
            p["partial_done"] = True
            return
        if not self._cancel_server_stop(p):
            return
        bid, ask = p["bid"], p["ask"] or p["bid"]
        try:
            fill = self.ob.sell(p["etf"], part, bid, ask, urgent=True) if not p.get("virtual") else (bid, "virtual")
        except Exception as e:  # noqa: BLE001
            log.warning("%s: venta parcial de %s falló: %s", self.name, p["etf"], e)
            fill = None
        if not fill:
            self._place_server_stop(self.cfg, now)
            return
        price, order_id = fill
        old = self.store.trade(p["id"])
        rest = round(p["qty"] - part, 4)
        self.store.close_trade(p["id"], {"qty": part, "sell_time": now.isoformat(), "sell_price": price,
                                         "held_s": (now - p["time"]).total_seconds(), "exit_reason": "Partial take profit",
                                         "pnl": round((price - p["buy"]) * part, 2), "pnl_pct": price / p["buy"] - 1,
                                         "und_sell": self.last_und or None, "sell_order": order_id})
        keep = {k: old[k] for k in ("bot", "side", "strategy", "signal", "signal_key", "kind", "marker", "contract",
                                    "strike", "expiry", "buy_time", "buy_price", "und_buy", "vwap", "buy_order", "day",
                                    "spread_buy", "slip_buy")}
        new_id = self.store.open_trade({**keep, "qty": rest})
        p.update(id=new_id, qty=rest, partial_done=True)
        if pr.get("be_after_partial"):
            p["be"] = True
        log.info("%s PARTIAL SELL %s× %s @ %.2f", self.name, part, p["etf"], price)
        self.tg.send(tg_msg_sold(self.store.trade(old["id"]), now))
        self._place_server_stop(self.cfg, now)
        self.publish_status(now)

    # ------------------------------------------------------------------ señales de TradingView
    def process_commands(self, now: datetime, can_trade: bool = True) -> None:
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
                pinfo = {"side": p["side"], "gain_pct": bid / p["buy"] - 1, "minutes": (now - p["time"]).total_seconds() / 60}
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
                    elif (rules.get("entry") or {}).get("mode") == "pullback":
                        if not getattr(self, "pending", None):
                            self.pending = {"side": arg, "until": i + rules["entry"]["max_wait"], "label": label,
                                            "day": now.date()}
                            self._log(now, label, arg, f"waiting for pullback ({rules['entry']['max_wait']} min max)")
                    else:
                        self._open(arg, c[i], now, label, prot)
