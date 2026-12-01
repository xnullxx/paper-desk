"""Costes de la simulación: horquilla de compra/venta y retraso de ejecución.

Tres modelos, elegibles en el panel:
- "simple":    1 céntimo en contra en cada compra y venta, al cierre del mismo minuto en que se decide (el modelo
               original; optimista con ETFs poco líquidos, pesimista con los muy líquidos).
- "realista":  media horquilla según el ETF (liquidez) y su precio, más ancha al abrir y al cerrar la sesión, y la
               orden se ejecuta en el minuto SIGUIENTE a la decisión (a su apertura), como hace el bot en vivo.
- "pesimista": como el realista pero con el doble de horquilla y algo de deslizamiento extra.
- "medido":    la horquilla de verdad de ese ETF, medida con las cotizaciones de Alpaca (spreads.py), y llenado parcial:
               en cada minuto solo entra una parte de lo que se negoció. Sin medición, usa la del realista.

Los stops (stop de pérdida, objetivo, trailing, tiempo máximo, cierre del día) se vigilan en vivo cada ~2 s, así que en
la simulación se ejecutan en el mismo minuto, al precio de compra (bid) de ese momento.
"""
from __future__ import annotations

MODELS = {
    "simple": "1 céntimo por orden, sin retraso",
    "realista": "horquilla según ETF y hora, ejecución en el minuto siguiente",
    "pesimista": "el doble de horquilla y deslizamiento extra",
    "medido": "horquilla medida con cotizaciones reales y llenado parcial",
}

# Media horquilla típica en puntos básicos (0,01 %) del precio. Muy líquidos ~0,5 pb; menos líquidos, más.
_TIER_BPS = {
    1: ("SPY QQQ IWM DIA TQQQ SQQQ SPXL SPXS SOXL SOXS SSO SDS QLD QID SH PSQ TNA TZA TLT GLD XLK XLF XLE "
        "AAPL MSFT NVDA AMZN META GOOGL TSLA AMD TSLL NVDL", 0.6),
    3: ("BTC/USD", 2.5),
    4: ("ETH/USD", 4.0),
    2: ("SOXX UDOW SDOW TECL TECS FAS FAZ LABU LABD YINN YANG TMF TMV XBI FXI RWM DOG UGL GLL TBF ERX ERY "
        "NVD NVDD TSLQ TSLS AAPU AAPD MSFU MSFD AMZU METU GGLL AMDL", 2.0),
}
_BPS = {s: bps for syms, bps in _TIER_BPS.values() for s in syms.split()}
PARTICIPATION = 0.10  # parte del volumen de un minuto que puede entrar sin mover el precio
MIN_SHARES = 100.0
_DEFAULT_BPS = 4.0  # cualquier otro: poco líquido


def bps_of(sym: str) -> float:
    return _BPS.get(sym, _DEFAULT_BPS)


class Costs:
    def __init__(self, model: str = "simple"):
        self.model = model if model in MODELS else "realista"
        self.delay = 0 if self.model == "simple" else 1
        self.partial = self.model == "medido"

    def half(self, sym: str, price: float, k: int, n: int) -> float:
        """Media horquilla (en $) para `sym` al precio `price` en el minuto k de una sesión de n minutos."""
        if self.model == "simple":
            return 0.01
        if self.model == "medido":
            from .spreads import half_bps
            m = half_bps(sym, k, n)
            if m:
                return max(0.005, price * m / 1e4)
        base = max(0.005, price * bps_of(sym) / 1e4)
        mult = 3.0 if k < 5 else 1.8 if k < 15 else 1.3 if n - k <= 10 else 1.0
        h = base * mult
        if self.model == "pesimista":
            h = h * 2 + price * 1e-4
        return h

    def fill(self, day, k: int, n: int) -> tuple[float | None, int]:
        """Precio de referencia y minuto en que se ejecuta una orden decidida al cierre del minuto k."""
        j = min(k + self.delay, n - 1)
        if j > k:
            p = day.o[j] if day.o[j] is not None else day.close_at(j)
        else:
            p = day.close_at(k)
        return p, j

    @staticmethod
    def fee(sym: str) -> float:
        """Comisión por orden (fracción del importe): solo la cripto la tiene, en todos los modelos."""
        from .config import CRYPTO_FEE, is_crypto
        return CRYPTO_FEE if is_crypto(sym) else 0.0

    def buy(self, sym: str, day, k: int, n: int) -> float | None:
        p, j = self.fill(day, k, n)
        return round((p + self.half(sym, p, j, n)) * (1 + self.fee(sym)), 2) if p else None

    def sell(self, sym: str, day, k: int, n: int) -> float | None:
        p, j = self.fill(day, k, n)
        return round((p - self.half(sym, p, j, n)) * (1 - self.fee(sym)), 2) if p else None

    # ------------------------------------------------------------------ llenado parcial (modelo "medido")
    def cap(self, sym: str, day, j: int) -> float:
        """Acciones que pueden entrar en el minuto j: el 10 % de lo negociado, y nunca menos de 100 (siempre hay alguien
        dando precio). La cripto se compra en fracciones: ahí se mide en dinero (1.000 $)."""
        vol = (day.v[j] or 0.0) if day and 0 <= j < len(day.v) else 0.0
        from .config import is_crypto
        if is_crypto(sym):
            px = day.close_at(j) if day else None
            return max(vol * PARTICIPATION, 1000.0 / px) if px else 0.0
        return max(vol * PARTICIPATION, MIN_SHARES)

    def take(self, sym: str, day, k: int, n: int, qty: float) -> float:
        """Cuántas acciones entran de una compra de `qty` decidida en el minuto k (en vivo se intenta unos segundos)."""
        if not self.partial or not day:
            return qty
        return round(min(qty, self.cap(sym, day, min(k + self.delay, n - 1))), 4)

    def give(self, sym: str, day, k: int, n: int, qty: float, bid: float | None = None) -> float | None:
        """Precio medio al vender `qty`: lo que no cabe en el primer minuto se vende en los siguientes, a su precio."""
        first = round(bid, 2) if bid is not None else self.sell(sym, day, k, n)
        if first is None or not self.partial or not day:
            return first
        j = k if bid is not None else min(k + self.delay, n - 1)
        left, value, px = qty, 0.0, first
        while True:
            f = left if j >= n - 1 else min(left, self.cap(sym, day, j))
            value += f * px
            left -= f
            if left <= 1e-9:
                return round(value / qty, 4)
            j += 1
            c = day.close_at(j)
            px = round(self.bid(sym, c, j, n), 2) if c else px

    def bid(self, sym: str, px: float, k: int, n: int) -> float:
        """Precio de venta inmediato (stops) con el último precio `px` del minuto k."""
        return (px - self.half(sym, px, k, n)) * (1 - self.fee(sym))


def get(model: str | None) -> Costs:
    return Costs(model or "simple")
