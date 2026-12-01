"""Broker y datos de Alpaca (cuenta PAPER): velas de 1 min, cotizaciones y órdenes con fracciones de ETF."""
from __future__ import annotations

import logging
import time as _time
from datetime import datetime

from alpaca.data.enums import DataFeed
from alpaca.data.historical.crypto import CryptoHistoricalDataClient
from alpaca.data.historical.stock import StockHistoricalDataClient
from alpaca.data.requests import (CryptoBarsRequest, CryptoLatestQuoteRequest, CryptoLatestTradeRequest, StockBarsRequest,
                                  StockLatestQuoteRequest, StockLatestTradeRequest)
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, OrderStatus, TimeInForce
from alpaca.trading.requests import LimitOrderRequest, MarketOrderRequest, StopOrderRequest

from . import config
from .indicators import Bar

log = logging.getLogger("qqqbots")

FILLED = {OrderStatus.FILLED}
DEAD = {OrderStatus.CANCELED, OrderStatus.EXPIRED, OrderStatus.REJECTED, OrderStatus.DONE_FOR_DAY}


def _q(x) -> float:
    return round(float(x or 0), 9)


def _tif(sym: str):
    """La cripto no admite órdenes "del día": van como GTC (se cancelan igual si no entran)."""
    return TimeInForce.GTC if config.is_crypto(sym) else TimeInForce.DAY


def _psym(sym: str) -> str:
    """Símbolo de la posición en Alpaca: la cripto va sin barra (BTC/USD -> BTCUSD)."""
    return sym.replace("/", "")


class AlpacaBroker:
    def __init__(self):
        if not (config.ALPACA_API_KEY and config.ALPACA_SECRET_KEY):
            raise RuntimeError("Faltan las claves de Alpaca: ponlas en el panel (Ajustes → Conexiones).")
        k, s = config.ALPACA_API_KEY, config.ALPACA_SECRET_KEY
        self.trading = TradingClient(k, s, paper=config.ALPACA_PAPER)
        self.stocks = StockHistoricalDataClient(k, s)
        self.crypto = CryptoHistoricalDataClient(k, s)
        self.feed = DataFeed.SIP if config.ALPACA_DATA_FEED.lower() == "sip" else DataFeed.IEX
        self._part: dict = {}  # ventas que entraron solo en parte: (símbolo, cantidad) -> (vendido, dinero)

    # ------------------------------------------------------------------ cuenta / reloj
    def check(self) -> dict:
        a = self.trading.get_account()
        return {"status": str(a.status), "equity": float(a.equity), "buying_power": float(a.buying_power),
                "last_equity": float(a.last_equity or 0), "paper": config.ALPACA_PAPER}

    def clock(self):
        return self.trading.get_clock()

    # ------------------------------------------------------------------ datos
    def bars(self, start: datetime, end: datetime | None = None, symbol: str = "QQQ") -> list[Bar]:
        """Velas de 1 min de la sesión normal (9:30–16:00) con el feed configurado (IEX gratis, en tiempo real)."""
        if config.is_crypto(symbol):
            raw = self.crypto.get_crypto_bars(CryptoBarsRequest(symbol_or_symbols=symbol, timeframe=TimeFrame.Minute,
                                                                start=start, end=end)).data.get(symbol, [])
        else:
            req = StockBarsRequest(symbol_or_symbols=symbol, timeframe=TimeFrame.Minute, start=start, end=end, feed=self.feed)
            raw = self.stocks.get_stock_bars(req).data.get(symbol, [])
        out = []
        for b in raw:
            t = b.timestamp.astimezone(config.ET)
            if t.hour * 60 + t.minute < 9 * 60 + 30 or t.hour >= 16:
                continue
            out.append(Bar(t, float(b.open), float(b.high), float(b.low), float(b.close), float(b.volume)))
        return out

    def quote(self, sym: str):
        """Bid/ask del ETF. Con el feed gratuito (IEX) a veces falta un lado o sale una horquilla absurda:
        entonces se usa el último precio negociado con 1 centavo a cada lado."""
        try:
            if config.is_crypto(sym):
                q = self.crypto.get_crypto_latest_quote(CryptoLatestQuoteRequest(symbol_or_symbols=sym))[sym]
            else:
                q = self.stocks.get_stock_latest_quote(StockLatestQuoteRequest(symbol_or_symbols=sym, feed=self.feed))[sym]
            bid, ask = float(q.bid_price or 0), float(q.ask_price or 0)
            if bid > 0 and ask >= bid and (ask - bid) / ((ask + bid) / 2) <= 0.005:
                return bid, ask
            if config.is_crypto(sym):
                t = self.crypto.get_crypto_latest_trade(CryptoLatestTradeRequest(symbol_or_symbols=sym))[sym]
            else:
                t = self.stocks.get_stock_latest_trade(StockLatestTradeRequest(symbol_or_symbols=sym, feed=self.feed))[sym]
            px = float(t.price or 0)
            if px <= 0:
                return None
            return round(px - 0.01, 2), round(px + 0.01, 2)
        except Exception as e:  # noqa: BLE001
            log.warning("Cotización %s falló: %s", sym, e)
            return None

    # ------------------------------------------------------------------ órdenes
    def _wait(self, order_id, seconds: float):
        end = _time.time() + seconds
        o = self.trading.get_order_by_id(order_id)
        while _time.time() < end and o.status not in FILLED | DEAD:
            _time.sleep(0.5)
            o = self.trading.get_order_by_id(order_id)
        return o

    def _limit_round(self, side: OrderSide, sym: str, qty: float, price: float, wait: float):
        """Una orden límite: espera `wait` s, cancela lo que falte y devuelve (cantidad, precio medio, id)."""
        o = self.trading.submit_order(LimitOrderRequest(symbol=sym, qty=qty, side=side, time_in_force=_tif(sym),
                                                        limit_price=round(max(price, 0.01), 2)))
        o = self._wait(o.id, wait)
        if o.status not in FILLED:
            try:
                self.trading.cancel_order_by_id(o.id)
            except Exception:  # noqa: BLE001
                pass
            _time.sleep(0.4)
            o = self.trading.get_order_by_id(o.id)
        f = _q(o.filled_qty)
        return f, (float(o.filled_avg_price) if f else 0.0), str(o.id)

    def buy(self, sym: str, qty: float, bid: float, ask: float):
        """Compra paciente: precio medio y, por pasos, hasta el ask. Si no entra nada, no se opera.
        En cripto la comisión se cobra en monedas: la cantidad que se devuelve es la que de verdad llega a la cuenta."""
        before = self.has_position(sym) if config.is_crypto(sym) else 0.0
        remaining, value, last_id = qty, 0.0, ""
        for frac in config.ENTRY_STEPS:
            b, a = self.quote(sym) or (bid, ask)
            mid, half = (a + b) / 2, (a - b) / 2
            f, px, last_id = self._limit_round(OrderSide.BUY, sym, remaining, min(a, mid + frac * half), config.ENTRY_STEP_WAIT)
            if f:
                value += f * px
                remaining = _q(remaining - f)
            if remaining <= 0:
                break
        filled = _q(qty - remaining)
        if filled <= 0:
            return None
        avg = value / filled
        if config.is_crypto(sym):
            got = _q(self.has_position(sym) - before)
            if 0 < got < filled:
                filled = got
        return avg, filled, last_id

    def sell(self, sym: str, qty: float, bid: float, ask: float, urgent: bool = True):
        """Venta: dos intentos con límite al bid y, si no entra, a mercado. En cripto, el precio que se devuelve ya
        descuenta la comisión (se cobra en dólares al vender)."""
        crypto = config.is_crypto(sym)
        key = (sym, _q(qty))
        if crypto:
            held = self.has_position(sym)
            if 0 < held < qty:
                qty = held
        sold, value = self._part.pop(key, (0.0, 0.0))  # lo que ya se vendió en un intento anterior
        remaining, last_id = _q(qty - sold), ""
        for attempt in range(3):
            if attempt < 2:
                q = self.quote(sym)
                px = round(q[0], 2) if q and q[0] > 0 else round(bid, 2)
                req = LimitOrderRequest(symbol=sym, qty=remaining, side=OrderSide.SELL, time_in_force=_tif(sym),
                                        limit_price=max(px, 0.01))
            else:
                req = MarketOrderRequest(symbol=sym, qty=remaining, side=OrderSide.SELL, time_in_force=_tif(sym))
            try:
                o = self.trading.submit_order(req)
            except Exception:
                if qty - remaining > 0:
                    self._part[key] = (_q(qty - remaining), value)
                raise
            last_id = str(o.id)
            o = self._wait(o.id, 5 if attempt < 2 else 15)
            if o.status not in FILLED:
                try:
                    self.trading.cancel_order_by_id(o.id)
                except Exception:  # noqa: BLE001
                    pass
                _time.sleep(0.5)
                o = self.trading.get_order_by_id(o.id)
            f = _q(o.filled_qty)
            if f:
                value += f * float(o.filled_avg_price)
                remaining = _q(remaining - f)
            if remaining <= 0:
                return value / qty * (1 - config.CRYPTO_FEE if crypto else 1), last_id
        log.error("Venta incompleta de %s: quedan %s", sym, remaining)
        if qty - remaining > 0:
            self._part[key] = (_q(qty - remaining), value)  # el reintento vende solo lo que queda
        return None

    # ------------------------------------------------------------------ órdenes límite que se quedan puestas
    def place_limit(self, sym: str, qty: float, side: str, price: float) -> str:
        """Orden límite del día ("buy" o "sell") que se queda puesta hasta que entra o se quita. Devuelve su id; su estado
        se mira con order_state y se quita con cancel_stop."""
        o = self.trading.submit_order(LimitOrderRequest(symbol=sym, qty=qty, side=OrderSide.BUY if side == "buy" else OrderSide.SELL,
                                                        time_in_force=_tif(sym), limit_price=round(max(price, 0.01), 2)))
        return str(o.id)

    # ------------------------------------------------------------------ stop de protección dentro de Alpaca
    def place_stop(self, sym: str, qty: float, stop_price: float) -> str:
        """Orden stop de venta (del día) que Alpaca ejecuta aunque el programa esté apagado. Devuelve su id."""
        if config.is_crypto(sym):
            raise RuntimeError("Alpaca no admite órdenes stop normales en cripto: el programa vigila el stop")
        o = self.trading.submit_order(StopOrderRequest(symbol=sym, qty=qty, side=OrderSide.SELL,
                                                       time_in_force=TimeInForce.DAY, stop_price=round(stop_price, 2)))
        return str(o.id)

    def order_state(self, order_id: str) -> dict:
        o = self.trading.get_order_by_id(order_id)
        st = getattr(o.status, "value", str(o.status))
        return {"status": st, "filled_qty": _q(o.filled_qty),
                "price": float(o.filled_avg_price) if o.filled_avg_price else 0.0}

    def cancel_stop(self, order_id: str) -> dict:
        """Cancela el stop de protección y espera a saber cómo quedó (cancelado, o ejecutado justo antes)."""
        try:
            self.trading.cancel_order_by_id(order_id)
        except Exception:  # noqa: BLE001  ya ejecutado o ya cancelado: se mira su estado abajo
            pass
        end = _time.time() + 4
        st = self.order_state(order_id)
        while _time.time() < end and st["status"] not in ("filled", "canceled", "expired", "rejected", "done_for_day"):
            _time.sleep(0.4)
            st = self.order_state(order_id)
        return st

    def cancel_open_orders(self) -> int:
        """Cancela las órdenes que hayan quedado vivas (p. ej. tras un cierre brusco del programa)."""
        return len(self.trading.cancel_orders() or [])

    def positions(self, symbols) -> dict[str, float]:
        """Posiciones de la cuenta en esos símbolos: {símbolo: acciones}."""
        mine = {_psym(s): s for s in symbols if s}
        return {mine[p.symbol]: _q(p.qty) for p in self.trading.get_all_positions() if p.symbol in mine}

    def has_position(self, sym: str) -> float:
        try:
            return _q(self.trading.get_open_position(_psym(sym)).qty)
        except Exception:  # noqa: BLE001
            return 0
