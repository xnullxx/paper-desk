"""Costes de la simulación: horquilla de compra/venta y retraso de ejecución.

Tres modelos, elegibles en el panel:
- "simple":    1 céntimo en contra en cada compra y venta, al cierre del mismo minuto en que se decide (el modelo
               original; optimista con ETFs poco líquidos, pesimista con los muy líquidos).
- "realista":  media horquilla según el ETF (liquidez) y su precio, más ancha al abrir y al cerrar la sesión, y la
               orden se ejecuta en el minuto SIGUIENTE a la decisión (a su apertura), como hace el bot en vivo.
- "pesimista": como el realista pero con el doble de horquilla y algo de deslizamiento extra.

Los stops (stop de pérdida, objetivo, trailing, tiempo máximo, cierre del día) se vigilan en vivo cada ~2 s, así que en
la simulación se ejecutan en el mismo minuto, al precio de compra (bid) de ese momento.
"""
from __future__ import annotations

MODELS = {
    "simple": "1 céntimo por orden, sin retraso",
    "realista": "horquilla según ETF y hora, ejecución en el minuto siguiente",
    "pesimista": "el doble de horquilla y deslizamiento extra",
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
_DEFAULT_BPS = 4.0  # cualquier otro: poco líquido


def bps_of(sym: str) -> float:
    return _BPS.get(sym, _DEFAULT_BPS)


class Costs:
    def __init__(self, model: str = "simple"):
        self.model = model if model in MODELS else "realista"
        self.delay = 0 if self.model == "simple" else 1

    def half(self, sym: str, price: float, k: int, n: int) -> float:
        """Media horquilla (en $) para `sym` al precio `price` en el minuto k de una sesión de n minutos."""
        if self.model == "simple":
            return 0.01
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

    def bid(self, sym: str, px: float, k: int, n: int) -> float:
        """Precio de venta inmediato (stops) con el último precio `px` del minuto k."""
        return (px - self.half(sym, px, k, n)) * (1 - self.fee(sym))


def get(model: str | None) -> Costs:
    return Costs(model or "simple")
