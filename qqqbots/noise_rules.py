"""Reglas configurables de los bots de zona de ruido: UNA sola fuente para el bot en vivo y para la simulación.

Idea: Zarattini, Aziz y Barbon (2024), "Beat the Market: An Effective Intraday Momentum Strategy". Cada día la zona
normal del índice es la apertura (o el cierre de ayer) ± el movimiento medio desde la apertura a esa hora en los
últimos N días; fuera de la zona se opera a favor del movimiento.

Los valores por defecto de NoiseConfig son los neutros del estudio (14 días, cada 30 min, salida al volver a la zona o
cruzar el VWAP). La configuración de cada bot viene de su ficha (strategies.py: privado/estrategias.json o el ejemplo)
y lo que se cambie en el panel se guarda en su base (meta "noise_cfg").

En las decisiones, "CALL" = posición larga (ETF alcista) y "PUT" = apuesta a la baja (ETF inverso). Nunca hay ventas
en corto de verdad: la apuesta a la baja se hace comprando el ETF inverso.
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, fields
from datetime import date

from . import config

CHECK_TIMES = [f"{h}:{m:02d}" for h in range(10, 16) for m in (0, 30)]  # 10:00 … 15:30


def minute_of(hhmm: str) -> int:
    """Minutos desde las 9:30 (la comprobación de las 10:00 usa la vela que cierra a las 10:00 -> 30)."""
    h, m = (int(x) for x in hhmm.split(":"))
    return (h - 9) * 60 + m - 30


@dataclass
class NoiseConfig:
    # --- cuándo abrir
    allow_long: bool = True             # comprar el ETF alcista cuando el índice supera el techo de la zona
    allow_short: bool = True            # comprar el ETF inverso cuando el índice baja del suelo
    long_need_vwap: bool = False        # ...y además el índice está por encima de su VWAP del día
    short_need_vwap: bool = False       # ...y además por debajo de su VWAP
    trend_ma: int = 0                   # 0 = no; N = solo a favor de la media de N días (cierre de ayer vs media)
    gap_skip: float = 0.0               # 0 = no; 0.02 = no operar el día que abre con un hueco de más del 2 %
    checks: list = field(default_factory=lambda: list(CHECK_TIMES))
    lookback: int = 14                  # días de historia para la zona
    band_mult: float = 1.0              # ancho de la zona (×)
    max_trades_day: int = 0             # 0 = sin límite
    reenter_after_stop: bool = True     # volver a entrar el mismo día después de un stop
    # --- cuándo cerrar
    stop_loss: float = 0.0              # 0 = sin stop; caída del ETF desde la compra
    take_profit: float = 0.0            # 0 = no; subida del ETF desde la compra
    trailing: float = 0.0               # 0 = no; caída del ETF desde su máximo desde la compra
    exit_back_in_zone: bool = True      # en las comprobaciones: cerrar si el índice vuelve dentro de la zona
    exit_cross_vwap: bool = True        # en las comprobaciones: cerrar si el índice cruza su VWAP en contra
    reverse_on_opposite: bool = False   # en las comprobaciones: si rompe por el otro lado, cerrar y darse la vuelta
    max_hold_min: int = 0               # 0 = sin límite; minutos como máximo en una operación
    close_before_min: int = 5           # vender N minutos antes del cierre (siempre cierra el día)
    # --- tamaño
    size_pct: float = 1.0               # parte del capital que usa cada operación (máximo)
    vol_target: float = 0.0             # 0 = no; 0.25 = ajustar el tamaño para que la posición se mueva ~25 % anual
    vol_days: int = 20                  # días para medir la volatilidad del índice (si vol_target)
    leverage: int = 1                   # 1, 2 o 3 = ETFs del índice sin apalancar, 2x o 3x (según el índice)

    @classmethod
    def from_dict(cls, d: dict | None) -> "NoiseConfig":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in (d or {}).items() if k in names})

    def to_dict(self) -> dict:
        return asdict(self)

    def marks(self, session_min: int = 390) -> list[int]:
        return sorted({minute_of(c) for c in self.checks if 0 < minute_of(c) < session_min})


def validate(d: dict, pairs: dict) -> NoiseConfig:
    """Ajusta cada valor a su rango (lo que llegue del panel)."""
    base = NoiseConfig().to_dict()
    clean = {}
    for k, default in base.items():
        v = d.get(k, default)
        try:
            if isinstance(default, bool):
                v = bool(v)
            elif isinstance(default, int):
                v = int(round(float(v)))
            elif isinstance(default, float):
                v = float(v)
            elif isinstance(default, list):
                v = [c for c in v if c in CHECK_TIMES]
        except (TypeError, ValueError):
            v = default
        clean[k] = v
    rng = {"trend_ma": (0, 200), "gap_skip": (0, 0.2), "lookback": (5, 60), "band_mult": (0.3, 3.0),
           "max_trades_day": (0, 10), "stop_loss": (0, 0.5), "take_profit": (0, 2.0), "trailing": (0, 0.5),
           "max_hold_min": (0, 390), "close_before_min": (1, 30), "size_pct": (0.05, 1.0),
           "vol_target": (0, 1.0), "vol_days": (5, 60)}
    for k, (lo, hi) in rng.items():
        clean[k] = min(hi, max(lo, clean[k]))
    if 0 < clean["trend_ma"] < 5:
        clean["trend_ma"] = 5
    clean["checks"] = sorted(set(clean["checks"]), key=minute_of) or base["checks"]
    if clean["leverage"] not in pairs:
        clean["leverage"] = max(pairs)
    if pairs[clean["leverage"]][1] is None:  # sin ETF inverso (algunas acciones): solo compras
        clean["allow_short"] = False
    if not (clean["allow_long"] or clean["allow_short"]):
        clean["allow_long"] = True
    return NoiseConfig.from_dict(clean)


def load(store, default: dict | None = None) -> NoiseConfig:
    """La configuración guardada del bot; lo que no esté guardado sale de su configuración por defecto."""
    return NoiseConfig.from_dict({**(default or {}), **json.loads(store.get_meta("noise_cfg") or "{}")})


def save(store, cfg: NoiseConfig) -> None:
    store.set_meta("noise_cfg", json.dumps(cfg.to_dict()))


# ============================================================================= textos (panel)

SCHEMA = [
    {"id": "open", "title": "Cuándo abrir una operación",
     "help": "En cada comprobación el bot mira dónde está el índice respecto a su zona normal del día.",
     "fields": [
         {"key": "allow_long", "type": "bool", "label": "Comprar (apostar a que sube)",
          "help": "Cuando el índice está por encima del techo de la zona, compra el ETF alcista (por ejemplo TQQQ)."},
         {"key": "allow_short", "type": "bool", "label": "Apostar a la baja",
          "help": "Cuando el índice está por debajo del suelo de la zona, compra el ETF inverso (por ejemplo SQQQ), que sube cuando el índice baja."},
         {"key": "long_need_vwap", "type": "bool", "label": "Para comprar, exigir además precio sobre el VWAP",
          "help": "El VWAP es el precio medio del día ponderado por volumen. Solo compra si el índice también está por encima."},
         {"key": "short_need_vwap", "type": "bool", "label": "Para apostar a la baja, exigir precio bajo el VWAP",
          "help": "Solo apuesta a la baja si el índice también está por debajo de su VWAP."},
         {"key": "trend_ma", "type": "int", "label": "Solo a favor de la tendencia (días)", "unit": "días", "min": 0, "max": 200,
          "off": 0, "help": "0 = apagado. Con N: si ayer el índice cerró por encima de su media de N días solo compra; si cerró por debajo, solo apuesta a la baja."},
         {"key": "gap_skip", "type": "pct", "label": "No operar si abre con un hueco mayor de", "min": 0, "max": 20, "off": 0,
          "help": "0 = apagado. Si el índice abre muy lejos del cierre de ayer (por ejemplo, más de un 2 %), ese día no abre operaciones."},
         {"key": "max_trades_day", "type": "int", "label": "Máximo de operaciones al día", "unit": "", "min": 0, "max": 10, "off": 0,
          "help": "0 = sin límite."},
         {"key": "reenter_after_stop", "type": "bool", "label": "Volver a entrar el mismo día tras un stop",
          "help": "Si salta el stop de pérdida, puede abrir otra operación en una comprobación posterior del mismo día."},
     ]},
    {"id": "zone", "title": "La zona normal y el horario",
     "help": "La zona es el movimiento que el índice suele hacer desde la apertura hasta cada hora.",
     "fields": [
         {"key": "checks", "type": "hours", "label": "Horas de comprobación (Nueva York)",
          "help": "A estas horas el bot decide si abrir, cerrar o no hacer nada. Por defecto, cada hora en punto de 10:00 a 15:00."},
         {"key": "lookback", "type": "int", "label": "Días de historia para calcular la zona", "unit": "días", "min": 5, "max": 60,
          "help": "Más días = zona más estable; menos días = se adapta antes a los cambios del mercado."},
         {"key": "band_mult", "type": "float", "label": "Ancho de la zona", "unit": "×", "min": 0.3, "max": 3, "step": 0.1,
          "help": "1 = el movimiento medio. Más ancha = menos operaciones, pero más claras; más estrecha = más operaciones."},
     ]},
    {"id": "close", "title": "Cuándo cerrar una operación",
     "help": "Siempre cierra antes del final del día: nunca se queda nada de un día para otro.",
     "fields": [
         {"key": "stop_loss", "type": "pct", "label": "Stop de pérdida", "min": 0, "max": 50, "off": 0,
          "help": "Vende si el ETF cae este % desde la compra (se vigila cada pocos segundos). 0 = sin stop."},
         {"key": "take_profit", "type": "pct", "label": "Recoger beneficios (take profit)", "min": 0, "max": 200, "off": 0,
          "help": "Vende si el ETF sube este % desde la compra. 0 = apagado (deja correr la ganancia hasta el cierre)."},
         {"key": "trailing", "type": "pct", "label": "Stop que sigue al precio (trailing)", "min": 0, "max": 50, "off": 0,
          "help": "Vende si el ETF cae este % desde el máximo que ha tocado desde la compra. 0 = apagado."},
         {"key": "exit_back_in_zone", "type": "bool", "label": "Cerrar si el índice vuelve dentro de la zona",
          "help": "En cada comprobación: si el índice ha vuelto a la zona normal, cierra."},
         {"key": "exit_cross_vwap", "type": "bool", "label": "Cerrar si el índice cruza su VWAP en contra",
          "help": "En cada comprobación: si es una compra y el índice baja del VWAP (o al revés), cierra."},
         {"key": "reverse_on_opposite", "type": "bool", "label": "Darse la vuelta si rompe por el otro lado",
          "help": "En cada comprobación: si estaba comprado y el índice rompe por debajo del suelo (o al revés), cierra y abre al revés."},
         {"key": "max_hold_min", "type": "int", "label": "Tiempo máximo en una operación", "unit": "min", "min": 0, "max": 390, "off": 0,
          "help": "0 = sin límite (hasta el cierre)."},
         {"key": "close_before_min", "type": "int", "label": "Vender antes del cierre", "unit": "min", "min": 1, "max": 30,
          "help": "Cuántos minutos antes del cierre del mercado vende lo que tenga."},
     ]},
    {"id": "size", "title": "Tamaño y apalancamiento",
     "help": "El capital y si se reinvierte se cambian arriba.",
     "fields": [
         {"key": "size_pct", "type": "pct", "label": "Parte del capital en cada operación", "min": 5, "max": 100,
          "help": "100 % = todo el capital del bot en cada operación."},
         {"key": "vol_target", "type": "pct", "label": "Ajustar el tamaño a la volatilidad", "min": 0, "max": 100, "off": 0,
          "help": "0 = apagado. Con un objetivo (por ejemplo 25 %), los días en que el índice está muy movido usa menos capital y los días tranquilos más, sin pasar nunca de la parte del capital de arriba. Es lo que hace el estudio original."},
         {"key": "vol_days", "type": "int", "label": "Días para medir la volatilidad", "unit": "días", "min": 5, "max": 60,
          "help": "Solo si el ajuste por volatilidad está activo."},
         {"key": "leverage", "type": "choice", "label": "ETF", "options": "pairs",
          "help": "3x se mueve el triple que el índice (más ganancia y más pérdida). No todos los índices tienen 2x o 1x."},
     ]},
]


def describe(cfg: NoiseConfig, bull: str, bear: str, und: str) -> str:
    """Resumen en una frase de la configuración (para el panel y el arranque)."""
    sides = []
    if cfg.allow_long:
        sides.append(f"compra {bull} si {und} supera el techo" + (" y está sobre el VWAP" if cfg.long_need_vwap else ""))
    if cfg.allow_short:
        sides.append(f"compra {bear} si baja del suelo" + (" y está bajo el VWAP" if cfg.short_need_vwap else ""))
    exits = []
    if cfg.stop_loss:
        exits.append(f"stop −{cfg.stop_loss * 100:g} %")
    if cfg.take_profit:
        exits.append(f"take profit +{cfg.take_profit * 100:g} %")
    if cfg.trailing:
        exits.append(f"trailing −{cfg.trailing * 100:g} % desde el máximo")
    if cfg.exit_back_in_zone:
        exits.append("cierra si vuelve a la zona")
    if cfg.exit_cross_vwap:
        exits.append("cierra si cruza el VWAP")
    if cfg.reverse_on_opposite:
        exits.append("se da la vuelta si rompe por el otro lado")
    if cfg.max_hold_min:
        exits.append(f"máximo {cfg.max_hold_min} min")
    extra = []
    if cfg.trend_ma:
        extra.append(f"solo a favor de la media de {cfg.trend_ma} días")
    if cfg.gap_skip:
        extra.append(f"no opera con huecos > {cfg.gap_skip * 100:g} %")
    if cfg.max_trades_day:
        extra.append(f"máx. {cfg.max_trades_day} operaciones/día")
    if cfg.size_pct < 1:
        extra.append(f"usa el {cfg.size_pct * 100:g} % del capital")
    if cfg.vol_target:
        extra.append(f"tamaño ajustado a una volatilidad del {cfg.vol_target * 100:g} % ({cfg.vol_days} días)")
    return (f"Comprueba a las {', '.join(cfg.checks)}; zona de {cfg.lookback} días ×{cfg.band_mult:g}; "
            + "; ".join(sides) + ". Salidas: " + (", ".join(exits) or "solo al cierre")
            + f"; vende {cfg.close_before_min} min antes del cierre." + (" " + "; ".join(extra) + "." if extra else ""))


# ============================================================================= decisiones (vivo y simulación)

def day_sides(cfg: NoiseConfig, op: float, pc: float, prev_closes: list[float]) -> tuple[set, str | None]:
    """Lados permitidos hoy según los filtros del día (hueco de apertura y tendencia)."""
    sides = ({"CALL"} if cfg.allow_long else set()) | ({"PUT"} if cfg.allow_short else set())
    if cfg.gap_skip and pc and abs(op / pc - 1) > cfg.gap_skip:
        return set(), f"hueco de apertura de {(op / pc - 1) * 100:+.1f} % (máximo {cfg.gap_skip * 100:g} %)"
    if cfg.trend_ma and len(prev_closes) >= cfg.trend_ma:
        ma = sum(prev_closes[-cfg.trend_ma:]) / cfg.trend_ma
        sides &= {"CALL"} if prev_closes[-1] > ma else {"PUT"}
    return sides, None


def zone(hist: list, k: int, op: float, pc: float, cfg: NoiseConfig) -> tuple[float, float, float] | None:
    """(suelo, techo, σ) para la vela k del día. `hist` = los últimos cfg.lookback días (objetos noise.Day)."""
    moves = [abs(h.close_at(k) / h.open - 1) for h in hist if k < h.n and h.open and h.close_at(k)]
    if len(moves) < max(3, cfg.lookback // 2):
        return None
    sigma = sum(moves) / len(moves) * cfg.band_mult
    return min(op, pc) * (1 - sigma), max(op, pc) * (1 + sigma), sigma


def at_check(cfg: NoiseConfig, pos_side: str | None, px: float, lb: float, ub: float, vwap: float | None,
             sides: set, trades_today: int, stopped_today: bool) -> list[tuple[str, str]]:
    """Qué hacer en una comprobación. Devuelve acciones en orden: ("close", motivo), ("open", lado),
    ("hold", ""), ("skip", motivo) o ("inside", "")."""
    out: list[tuple[str, str]] = []
    brk = "CALL" if px > ub else "PUT" if px < lb else None
    if pos_side:
        reason = None
        if cfg.reverse_on_opposite and brk and brk != pos_side:
            reason = "Reverse"
        elif cfg.exit_back_in_zone and ((pos_side == "CALL" and px < ub) or (pos_side == "PUT" and px > lb)):
            reason = "Back in zone"
        elif cfg.exit_cross_vwap and vwap and ((pos_side == "CALL" and px < vwap) or (pos_side == "PUT" and px > vwap)):
            reason = "VWAP cross"
        if not reason:
            return [("hold", "")]
        out.append(("close", reason))
    if brk is None:
        return out + [("inside", "")]
    if brk not in sides:
        return out + [("skip", "lado desactivado o filtrado hoy")]
    if cfg.max_trades_day and trades_today >= cfg.max_trades_day:
        return out + [("skip", f"ya hizo {trades_today} operaciones hoy (máximo {cfg.max_trades_day})")]
    if stopped_today and not cfg.reenter_after_stop:
        return out + [("skip", "hoy ya saltó un stop")]
    if vwap and brk == "CALL" and cfg.long_need_vwap and px <= vwap:
        return out + [("skip", "por debajo del VWAP")]
    if vwap and brk == "PUT" and cfg.short_need_vwap and px >= vwap:
        return out + [("skip", "por encima del VWAP")]
    return out + [("open", brk)]


def tick_exit(cfg: NoiseConfig, entry: float, bid: float, peak: float, held_min: float, mins_to_close: float) -> str | None:
    """Salidas que se vigilan en cada precio (no solo en las comprobaciones). `bid`/`peak` son del ETF."""
    if cfg.stop_loss and bid <= entry * (1 - cfg.stop_loss):
        return "Stop loss"
    if cfg.take_profit and bid >= entry * (1 + cfg.take_profit):
        return "Take profit"
    if cfg.trailing and peak > 0 and bid <= peak * (1 - cfg.trailing):
        return "Trailing stop"
    if cfg.max_hold_min and held_min >= cfg.max_hold_min:
        return "Time limit"
    if mins_to_close <= cfg.close_before_min:
        return "End of day"
    return None


def qty_for(capital: float, cfg: NoiseConfig, ask: float, frac: float | None = None) -> float:
    """Acciones (con fracciones) a comprar: `frac` del capital (por defecto cfg.size_pct)."""
    use = cfg.size_pct if frac is None else frac
    q = math.floor(capital * use / ask * 10 ** config.SHARES_FRACTION) / 10 ** config.SHARES_FRACTION
    return q if q * ask >= config.SHARES_MIN_ORDER else 0.0


# ============================================================================= simulación con las mismas reglas

def simulate(und: dict, etf: dict, bull: str, bear: str | None, start: date, end: date, cfg: NoiseConfig,
             capital: float = 100.0, compound: bool = True, costs=None, trace: dict | None = None) -> dict:
    """Repite días pasados minuto a minuto con las reglas de arriba (como el bot en vivo, pero con el cierre de
    cada minuto). `und`/`etf` = {fecha: noise.Day}; `costs` = costs.Costs (por defecto el modelo "simple").
    Devuelve operaciones, capital de los días con operaciones (equity) y resultado de TODOS los días (daily)."""
    from .costs import Costs
    from .market import vol_fraction

    costs = costs or Costs("simple")
    dates = sorted(und)
    trades, equity, daily = [], [], []
    realized = 0.0
    warm = max(cfg.lookback, cfg.trend_ma, cfg.vol_days if cfg.vol_target else 0)
    for idx, d in enumerate(dates):
        if not (start <= d <= end) or idx < warm + 1:
            continue
        q, prev = und[d], und[dates[idx - 1]]
        op, pc = q.open, prev.last
        if not op or not pc:
            continue
        cap = capital + realized if compound else capital
        hist = [und[x] for x in dates[idx - cfg.lookback: idx]]
        prev_closes = [und[x].last for x in dates[max(0, idx - max(cfg.trend_ma, 1)): idx]]
        sides, _ = day_sides(cfg, op, pc, prev_closes)
        if bear is None:
            sides.discard("PUT")
        frac = vol_fraction(cfg.size_pct, cfg.vol_target, cfg.leverage,
                            [und[x].last for x in dates[max(0, idx - cfg.vol_days - 1): idx]], cfg.vol_days)
        n = q.n
        checks = set(cfg.marks(n))
        vwap, pv, vv = [], 0.0, 0.0
        for k in range(n):
            if q.c[k] is not None and q.v[k] > 0:
                pv += (q.h[k] + q.l[k] + q.c[k]) / 3 * q.v[k]
                vv += q.v[k]
            vwap.append(pv / vv if vv else op)
        pos = None
        n_today, stopped = 0, False
        day_pnl = 0.0
        if trace is not None:
            trace.update(day=d, checks=[], vwap=vwap)

        def eday(sym: str):
            return etf[sym].get(d) if sym else None

        def close(k: int, reason: str, bid: float | None = None):
            """Cierra: a `bid` si salta un stop vigilado en el minuto k; si no, como orden (con retraso)."""
            nonlocal pos, day_pnl, stopped
            sell = costs.give(pos["etf"], eday(pos["etf"]), k, n, pos["qty"], bid)
            if sell is None:
                return
            pnl = pos["qty"] * (sell - pos["buy"])
            day_pnl += pnl
            trades.append({**pos, "sell": sell, "exit_k": k, "pnl": pnl, "pct": sell / pos["buy"] - 1, "reason": reason})
            stopped = stopped or reason == "Stop loss"
            pos = None

        for k in range(n):
            if pos:
                e = eday(pos["etf"])
                px = e.close_at(k) if e else None
                if px:
                    bid = costs.bid(pos["etf"], px, k, n)
                    pos["peak"] = max(pos["peak"], bid)
                    pos["mae"] = min(pos.get("mae", 0.0), bid / pos["buy"] - 1)
                    pos["mfe"] = max(pos.get("mfe", 0.0), bid / pos["buy"] - 1)
                    r = tick_exit(cfg, pos["buy"], bid, pos["peak"], k - pos["k"], n - (k + 1))
                    if r:
                        close(k, r, bid)
            if (k + 1) not in checks or n - (k + 1) <= cfg.close_before_min:
                continue
            px = q.close_at(k)
            z = zone(hist, k, op, pc, cfg)
            if px is None or not z:
                continue
            acts = at_check(cfg, pos["side"] if pos else None, px, z[0], z[1], vwap[k], sides, n_today, stopped)
            if trace is not None:
                trace["checks"].append({"k": k, "price": px, "lb": z[0], "ub": z[1], "acts": acts})
            for act, arg in acts:
                if act == "close" and pos:
                    close(k, arg)
                elif act == "open":
                    sym = bull if arg == "CALL" else bear
                    e = eday(sym)
                    buy = costs.buy(sym, e, k, n) if e else None
                    if not buy:
                        continue
                    qty = costs.take(sym, e, k, n, qty_for(cap, cfg, buy, frac))
                    if qty:
                        pos = {"day": d.isoformat(), "side": arg, "etf": sym, "k": k, "buy": buy, "qty": qty,
                               "peak": buy - 2 * costs.half(sym, buy, k, n), "und": px}
                        n_today += 1
        if pos:
            close(n - 1, "End of day")
        daily.append({"day": d.isoformat(), "pnl": day_pnl})
        if day_pnl:
            realized += day_pnl
            equity.append({"day": d.isoformat(), "capital": round(capital + realized, 2), "pnl": round(day_pnl, 2)})
    return {"trades": trades, "equity": equity, "daily": daily, "realized": realized}


# ============================================================================= sensibilidad

NOISE_PARAMS = [("lookback", "días de la zona", True, 5, 60), ("band_mult", "ancho de la zona", False, 0.3, 3.0),
                ("stop_loss", "stop de pérdida", False, 0, 0.5), ("take_profit", "take profit", False, 0, 2.0),
                ("trailing", "trailing", False, 0, 0.5), ("trend_ma", "media de tendencia", True, 5, 200),
                ("gap_skip", "hueco máximo", False, 0, 0.2), ("vol_target", "objetivo de volatilidad", False, 0, 1.0),
                ("max_hold_min", "tiempo máximo", True, 0, 390)]


def param_space(cfg: NoiseConfig) -> list[dict]:
    from dataclasses import replace
    return [{"label": label, "base": getattr(cfg, key), "is_int": is_int, "lo": lo, "hi": hi, "key": key,
             "set": (lambda c, v, key=key: replace(c, **{key: v}))}
            for key, label, is_int, lo, hi in NOISE_PARAMS if getattr(cfg, key)]


def with_values(cfg: NoiseConfig, params: list[dict], values) -> NoiseConfig:
    for p, v in zip(params, values):
        cfg = p["set"](cfg, v)
    return cfg


def variants(cfg: NoiseConfig) -> list[tuple[str, str, NoiseConfig]]:
    """La misma configuración con cada número importante un 25 % más bajo y más alto (los que están activos)."""
    from dataclasses import replace
    fields_ = [("lookback", "días de la zona", True, 5, 60), ("band_mult", "ancho de la zona", False, 0.3, 3.0),
               ("stop_loss", "stop de pérdida", False, 0, 0.5), ("take_profit", "take profit", False, 0, 2.0),
               ("trailing", "trailing", False, 0, 0.5), ("trend_ma", "media de tendencia", True, 5, 200),
               ("gap_skip", "hueco máximo", False, 0, 0.2), ("vol_target", "objetivo de volatilidad", False, 0, 1.0),
               ("max_hold_min", "tiempo máximo", True, 0, 390)]
    out = []
    for key, label, is_int, lo, hi in fields_:
        base = getattr(cfg, key)
        if not base:
            continue
        for f, tag in ((0.75, "−25 %"), (1.25, "+25 %")):
            v = int(round(base * f)) if is_int else round(base * f, 4)
            if is_int and v == base:
                v = base - 1 if f < 1 else base + 1
            v = min(hi, max(lo, v))
            if v != base:
                out.append((label, tag, replace(cfg, **{key: v})))
    return out
