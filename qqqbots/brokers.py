"""Dónde se envían las órdenes. Los precios (velas, cotizaciones y calendario) vienen siempre de Alpaca, que los da gratis;
las órdenes pueden ir a:

- "alpaca":  la cuenta paper de Alpaca (por defecto).
- "local":   una cuenta simulada dentro de este ordenador: compra al ask y vende al bid de Alpaca, sin enviar nada. Sirve
             para probar sin tocar la cuenta paper.
- "tradier": la cuenta de pruebas (sandbox) de Tradier. Solo acciones enteras. Nunca la cuenta real.

Otro bróker = otra clase con los mismos métodos que AlpacaBroker (buy, sell, place_limit, place_stop, order_state,
cancel_stop, cancel_open_orders, positions, has_position, check) y los datos de AlpacaBroker.
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
import time as _time

from . import config

log = logging.getLogger("qqqbots")
NAMES = {"alpaca": "Alpaca (cuenta paper)", "local": "Simulado en este ordenador", "tradier": "Tradier (cuenta de pruebas)"}
FINAL = ("filled", "canceled", "expired", "rejected", "done_for_day")


def current() -> str:
    return config.BROKER if config.BROKER in NAMES else "alpaca"


def make():
    """El bróker elegido, ya con sus datos. Lanza si no se puede conectar."""
    from .broker_alpaca import AlpacaBroker
    data = AlpacaBroker()
    kind = current()
    if kind == "local":
        return LocalBroker(data)
    if kind == "tradier":
        return TradierBroker(data)
    return data


class DataFrom:
    """Velas, cotizaciones y reloj de Alpaca."""
    whole_shares = False

    def __init__(self, data):
        self.data = data

    def bars(self, *a, **k):
        return self.data.bars(*a, **k)

    def quote(self, sym):
        return self.data.quote(sym)

    def clock(self):
        return self.data.clock()


# ============================================================================= cuenta simulada en este ordenador

class LocalBroker(DataFrom):
    START = 10_000.0

    def __init__(self, data, path=None):
        super().__init__(data)
        self.path = path or config.DATA_DIR / "broker_local.json"
        self._lock = threading.RLock()
        try:
            d = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.cash = float(d.get("cash", self.START))
        self.held: dict[str, float] = {k: float(v) for k, v in (d.get("held") or {}).items()}
        self.orders: dict[str, dict] = d.get("orders") or {}
        self.n = int(d.get("n", 0))

    def _save(self) -> None:
        live = {k: o for k, o in self.orders.items()}
        if len(live) > 200:  # las viejas ya cerradas no hacen falta
            for k in [k for k, o in live.items() if o["status"] in FINAL][:-100]:
                live.pop(k)
            self.orders = live
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"cash": round(self.cash, 6), "held": self.held, "orders": self.orders, "n": self.n}), encoding="utf-8")
        os.replace(tmp, self.path)

    def _id(self) -> str:
        self.n += 1
        return f"local-{self.n}"

    def _fill(self, sym: str, qty: float, side: str, price: float) -> None:
        fee = config.CRYPTO_FEE if config.is_crypto(sym) else 0.0
        if side == "buy":
            self.cash -= qty * price
            self.held[sym] = round(self.held.get(sym, 0.0) + qty * (1 - fee), 9)
        else:
            self.cash += qty * price * (1 - fee)
            left = round(self.held.get(sym, 0.0) - qty, 9)
            if left > 1e-9:
                self.held[sym] = left
            else:
                self.held.pop(sym, None)

    def check(self) -> dict:
        eq = self.cash
        for s, q in list(self.held.items()):
            b = self.quote(s)
            eq += q * (b[0] if b else 0.0)
        return {"status": "local", "equity": round(eq, 2), "buying_power": round(self.cash, 2), "last_equity": 0.0, "paper": True}

    def buy(self, sym, qty, bid, ask):
        with self._lock:
            b, a = self.quote(sym) or (bid, ask)
            if qty * a > self.cash + 1e-6:
                raise RuntimeError(f"la cuenta simulada solo tiene ${self.cash:,.2f}")
            got = qty * (1 - (config.CRYPTO_FEE if config.is_crypto(sym) else 0.0))
            self._fill(sym, qty, "buy", a)
            oid = self._id()
            self._save()
            return a, round(got, 9), oid

    def sell(self, sym, qty, bid, ask, urgent=True):
        with self._lock:
            qty = min(qty, self.held.get(sym, 0.0))
            if qty <= 0:
                raise RuntimeError(f"la cuenta simulada no tiene {sym}")
            b, a = self.quote(sym) or (bid, ask)
            self._fill(sym, qty, "sell", b)
            oid = self._id()
            self._save()
            return b * (1 - (config.CRYPTO_FEE if config.is_crypto(sym) else 0.0)), oid

    def place_limit(self, sym, qty, side, price):
        with self._lock:
            oid = self._id()
            self.orders[oid] = {"sym": sym, "qty": qty, "side": side, "price": round(price, 2), "status": "new", "filled_qty": 0.0, "fill": 0.0, "day": _today()}
            self._save()
            return oid

    def place_stop(self, sym, qty, stop_price):
        if config.is_crypto(sym):
            raise RuntimeError("en cripto el stop lo vigila el programa")
        return self.place_limit(sym, qty, "stop", stop_price)

    def order_state(self, oid):
        with self._lock:
            o = self.orders.get(oid)
            if not o:
                raise RuntimeError("no existe esa orden")
            if o["status"] == "new":
                if o["day"] != _today() and not config.is_crypto(o["sym"]):
                    o["status"] = "expired"
                else:
                    q = self.quote(o["sym"])
                    hit = q and ((o["side"] == "buy" and q[1] <= o["price"]) or (o["side"] == "sell" and q[0] >= o["price"]) or (o["side"] == "stop" and q[0] <= o["price"]))
                    if hit:
                        if o["side"] == "buy":
                            px, ok = min(o["price"], q[1]), o["qty"] * o["price"] <= self.cash + 1e-6
                        else:
                            px, ok = (q[0] if o["side"] == "stop" else max(o["price"], q[0])), self.held.get(o["sym"], 0.0) + 1e-6 >= o["qty"]
                        if ok:
                            self._fill(o["sym"], o["qty"], "buy" if o["side"] == "buy" else "sell", px)
                            o.update(status="filled", filled_qty=o["qty"], fill=px)
                        else:
                            o["status"] = "rejected"
                self._save()
            return {"status": o["status"], "filled_qty": o["filled_qty"], "price": o["fill"]}

    def cancel_stop(self, oid):
        with self._lock:
            st = self.order_state(oid)
            if st["status"] == "new":
                self.orders[oid]["status"] = st["status"] = "canceled"
                self._save()
            return st

    def cancel_open_orders(self) -> int:
        with self._lock:
            live = [k for k, o in self.orders.items() if o["status"] == "new"]
            for k in live:
                self.orders[k]["status"] = "canceled"
            if live:
                self._save()
            return len(live)

    def positions(self, symbols):
        return {s: q for s, q in self.held.items() if s in set(symbols)}

    def has_position(self, sym):
        return self.held.get(sym, 0.0)


def _today() -> str:
    from datetime import datetime
    return datetime.now(config.ET).date().isoformat()


# ============================================================================= Tradier (solo la cuenta de pruebas)

TRADIER = "https://sandbox.tradier.com/v1"  # la de verdad es api.tradier.com: aquí no existe a propósito
TRADIER_STATUS = {"pending": "new", "open": "new", "partially_filled": "partially_filled", "filled": "filled", "expired": "expired", "canceled": "canceled",
                  "rejected": "rejected", "error": "rejected", "calculated": "filled", "accepted_for_bidding": "new", "held": "new"}


def _http(method: str, url: str, token: str, data: dict | None = None):
    import requests
    r = requests.request(method, url, headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, data=data, timeout=15)
    if r.status_code in (401, 403):
        raise RuntimeError("Tradier no acepta ese token en la cuenta de pruebas")
    if r.status_code >= 400:
        raise RuntimeError(f"Tradier respondió {r.status_code}: {r.text[:120]}")
    return r.json()


def _list(x) -> list:
    """Tradier devuelve null, un objeto o una lista según cuántos haya."""
    return x if isinstance(x, list) else [x] if isinstance(x, dict) else []


class TradierBroker(DataFrom):
    whole_shares = True
    WAIT = 12.0

    def __init__(self, data, token: str | None = None, account: str | None = None, http=_http, sleep=_time.sleep):
        super().__init__(data)
        self.token, self.account = token or config.TRADIER_TOKEN, account or config.TRADIER_ACCOUNT
        if not (self.token and self.account):
            raise RuntimeError("Falta el token o la cuenta de pruebas de Tradier (Ajustes → Conexiones).")
        self._http, self._sleep = http, sleep

    def _call(self, method: str, path: str, data: dict | None = None):
        return self._http(method, TRADIER + path, self.token, data)

    def check(self) -> dict:
        b = self._call("GET", f"/accounts/{self.account}/balances").get("balances") or {}
        cash = (b.get("cash") or {}).get("cash_available") if isinstance(b.get("cash"), dict) else None
        return {"status": "tradier", "equity": float(b.get("total_equity") or 0), "buying_power": float(cash if cash is not None else b.get("total_cash") or 0), "last_equity": 0.0, "paper": True}

    def _order(self, sym: str, qty: float, side: str, kind: str, price: float | None = None) -> str:
        if config.is_crypto(sym):
            raise RuntimeError("Tradier no tiene cripto")
        n = int(math.floor(qty + 1e-9))
        if n < 1:
            raise RuntimeError("Tradier solo admite acciones enteras: el dinero del bot no llega para una")
        d = {"class": "equity", "symbol": sym, "side": side, "quantity": str(n), "type": kind, "duration": "day"}
        if kind == "limit":
            d["price"] = f"{max(price, 0.01):.2f}"
        if kind == "stop":
            d["stop"] = f"{price:.2f}"
        r = self._call("POST", f"/accounts/{self.account}/orders", d)
        o = r.get("order") or {}
        if not o.get("id"):
            raise RuntimeError("Tradier rechazó la orden: " + json.dumps(r.get("errors") or r)[:150])
        return str(o["id"])

    def order_state(self, oid: str) -> dict:
        o = self._call("GET", f"/accounts/{self.account}/orders/{oid}").get("order") or {}
        return {"status": TRADIER_STATUS.get(str(o.get("status")), "new"), "filled_qty": float(o.get("exec_quantity") or 0), "price": float(o.get("avg_fill_price") or 0)}

    def _wait(self, oid: str, seconds: float) -> dict:
        end, st = _time.monotonic() + seconds, self.order_state(oid)
        while st["status"] not in FINAL and _time.monotonic() < end:
            self._sleep(0.7)
            st = self.order_state(oid)
        return st

    def cancel_stop(self, oid: str) -> dict:
        try:
            self._call("DELETE", f"/accounts/{self.account}/orders/{oid}")
        except RuntimeError:
            pass  # ya estaba cerrada: se mira su estado
        return self._wait(oid, 4)

    def buy(self, sym, qty, bid, ask):
        """Límite al ask; lo que no entre en unos segundos se quita. None si no entra nada."""
        b, a = self.quote(sym) or (bid, ask)
        oid = self._order(sym, qty, "buy", "limit", a)
        st = self._wait(oid, self.WAIT)
        if st["status"] not in FINAL:
            st = self.cancel_stop(oid)
        return (st["price"], st["filled_qty"], oid) if st["filled_qty"] > 0 else None

    def sell(self, sym, qty, bid, ask, urgent=True):
        n = float(math.floor(qty + 1e-9))
        sold = value = 0.0
        oid = ""
        for kind in ("limit", "market"):
            b, a = self.quote(sym) or (bid, ask)
            oid = self._order(sym, n - sold, "sell", kind, b)
            st = self._wait(oid, 6 if kind == "limit" else 15)
            if st["status"] not in FINAL:
                st = self.cancel_stop(oid)
            sold += st["filled_qty"]
            value += st["filled_qty"] * st["price"]
            if n - sold < 1:
                return value / sold, oid
        log.error("Venta incompleta de %s en Tradier: quedan %s", sym, n - sold)
        return None

    def place_limit(self, sym, qty, side, price):
        return self._order(sym, qty, side, "limit", price)

    def place_stop(self, sym, qty, stop_price):
        return self._order(sym, qty, "sell", "stop", stop_price)

    def cancel_open_orders(self) -> int:
        n, got = 0, self._call("GET", f"/accounts/{self.account}/orders").get("orders")
        for o in _list(got.get("order") if isinstance(got, dict) else None):
            if TRADIER_STATUS.get(str(o.get("status"))) in ("new", "partially_filled"):
                try:
                    self._call("DELETE", f"/accounts/{self.account}/orders/{o['id']}")
                    n += 1
                except RuntimeError:
                    pass
        return n

    def _positions(self) -> dict[str, float]:
        p = self._call("GET", f"/accounts/{self.account}/positions").get("positions")
        return {str(x["symbol"]): float(x["quantity"]) for x in _list(p.get("position") if isinstance(p, dict) else None)}

    def positions(self, symbols):
        want = set(symbols)
        return {s: q for s, q in self._positions().items() if s in want}

    def has_position(self, sym):
        try:
            return self._positions().get(sym, 0.0)
        except Exception:  # noqa: BLE001
            return 0


def check_tradier(token: str, account: str, http=_http) -> dict:
    """¿Valen ese token y esa cuenta en el sandbox? Devuelve el saldo."""
    prof = (http("GET", TRADIER + "/user/profile", token).get("profile") or {})
    accts = [str(a.get("account_number")) for a in _list(prof.get("account"))]
    if account not in accts:
        raise RuntimeError("ese token es válido, pero no es de esa cuenta" + (f" (las suyas terminan en {', '.join(a[-4:] for a in accts)})" if accts else ""))
    return TradierBroker(None, token, account, http=http).check()


# ============================================================================= panel

def register(app, st) -> None:
    import re

    from fastapi import Body, HTTPException

    def info() -> dict:
        from .connections import mask
        return {"broker": current(), "names": NAMES, "tradier": {"token": mask(config.TRADIER_TOKEN), "account": mask(config.TRADIER_ACCOUNT)}}

    @app.get("/api/v2/broker")
    def get_broker():
        return info()

    @app.post("/api/v2/broker")
    def set_broker(body: dict = Body(...)):
        from .connections import open_positions
        kind = body.get("broker")
        if kind not in NAMES:
            raise HTTPException(400, "Ese bróker no existe.")
        if kind != current() and open_positions(st):
            raise HTTPException(409, "Hay operaciones abiertas. Ciérralas (o espera al cierre del día) antes de cambiar de bróker.")
        vals = {"BROKER": "" if kind == "alpaca" else kind}
        if kind == "tradier":
            token, acct = (body.get("token") or "").strip() or config.TRADIER_TOKEN, (body.get("account") or "").strip() or config.TRADIER_ACCOUNT
            if not re.fullmatch(r"[A-Za-z0-9]{20,64}", token or "") or not re.fullmatch(r"[A-Z0-9]{6,16}", acct or ""):
                raise HTTPException(400, "Pega el token de pruebas (sandbox) de Tradier y el número de esa cuenta (empieza por VA).")
            try:
                bal = check_tradier(token, acct)
            except RuntimeError as e:
                raise HTTPException(400, f"No se ha cambiado: {e}.") from None
            except Exception:  # noqa: BLE001
                raise HTTPException(400, "No pude conectar con Tradier. Revisa tu conexión.") from None
            vals.update(TRADIER_TOKEN=token, TRADIER_ACCOUNT=acct)
            config.save_env(vals)
            return {**info(), "balance": bal}
        config.save_env(vals)
        return info()
