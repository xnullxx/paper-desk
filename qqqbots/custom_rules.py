"""Bots creados desde cero: reglas por bloques ("SI … Y/O … ENTONCES"), sin código.

Un bot = índice que vigila + par de ETFs (alcista / inverso) + reglas:
  cuándo comprar, cuándo apostar a la baja, cuándo cerrar cada una, protecciones (stop, take profit, trailing,
  tiempo máximo, minutos antes del cierre) y límites (operaciones al día, pausa tras cerrar, % del capital).
Cada condición es  [operando] [comparación] [operando]  y los operandos son indicadores del índice calculados
minuto a minuto SOLO con datos pasados (sin mirar el futuro), así que la simulación y el bot en vivo deciden igual.

Este módulo tiene: el catálogo (textos en español para el panel), la validación de las reglas, el cálculo de
indicadores (DayCtx), la decisión en cada comprobación (decide) y la simulación (simulate).
"""
from __future__ import annotations

import copy
import json
from datetime import date

from . import noise_rules as R

# ============================================================================= índices y ETFs disponibles

UNDERLYINGS = {
    # Índices
    "QQQ": {"label": "Nasdaq-100 (QQQ)", "group": "Índices", "pairs": {3: ("TQQQ", "SQQQ"), 2: ("QLD", "QID"), 1: ("QQQ", "PSQ")}},
    "SPY": {"label": "S&P 500 (SPY)", "group": "Índices", "pairs": {3: ("SPXL", "SPXS"), 2: ("SSO", "SDS"), 1: ("SPY", "SH")}},
    "IWM": {"label": "Small caps (IWM)", "group": "Índices", "pairs": {3: ("TNA", "TZA"), 2: ("UWM", "TWM"), 1: ("IWM", "RWM")}},
    "DIA": {"label": "Dow Jones (DIA)", "group": "Índices", "pairs": {3: ("UDOW", "SDOW"), 2: ("DDM", "DXD"), 1: ("DIA", "DOG")}},
    # Sectores y países
    "SOXX": {"label": "Semiconductores (SOXX)", "group": "Sectores y países", "pairs": {3: ("SOXL", "SOXS")}},
    "XLK": {"label": "Tecnología (XLK)", "group": "Sectores y países", "pairs": {3: ("TECL", "TECS"), 1: ("XLK", None)}},
    "XLF": {"label": "Financieras (XLF)", "group": "Sectores y países", "pairs": {3: ("FAS", "FAZ"), 1: ("XLF", None)}},
    "XLE": {"label": "Energía (XLE)", "group": "Sectores y países", "pairs": {2: ("ERX", "ERY"), 1: ("XLE", None)}},
    "XBI": {"label": "Biotecnología (XBI)", "group": "Sectores y países", "pairs": {3: ("LABU", "LABD"), 1: ("XBI", None)}},
    "FXI": {"label": "China (FXI)", "group": "Sectores y países", "pairs": {3: ("YINN", "YANG"), 1: ("FXI", None)}},
    # Materias primas y bonos
    "GLD": {"label": "Oro (GLD)", "group": "Oro y bonos", "pairs": {2: ("UGL", "GLL"), 1: ("GLD", None)}},
    "TLT": {"label": "Bonos a 20 años (TLT)", "group": "Oro y bonos", "pairs": {3: ("TMF", "TMV"), 1: ("TLT", "TBF")}},
    # Acciones (con sus ETFs apalancados; algunas no tienen ETF inverso: solo compras)
    "NVDA": {"label": "Nvidia (NVDA)", "group": "Acciones", "pairs": {2: ("NVDL", "NVD"), 1: ("NVDA", "NVDD")}},
    "TSLA": {"label": "Tesla (TSLA)", "group": "Acciones", "pairs": {2: ("TSLL", "TSLQ"), 1: ("TSLA", "TSLS")}},
    "AAPL": {"label": "Apple (AAPL)", "group": "Acciones", "pairs": {2: ("AAPU", None), 1: ("AAPL", "AAPD")}},
    "MSFT": {"label": "Microsoft (MSFT)", "group": "Acciones", "pairs": {2: ("MSFU", None), 1: ("MSFT", "MSFD")}},
    "AMZN": {"label": "Amazon (AMZN)", "group": "Acciones", "pairs": {2: ("AMZU", None), 1: ("AMZN", None)}},
    "META": {"label": "Meta (META)", "group": "Acciones", "pairs": {2: ("METU", None), 1: ("META", None)}},
    "GOOGL": {"label": "Alphabet (GOOGL)", "group": "Acciones", "pairs": {2: ("GGLL", None), 1: ("GOOGL", None)}},
    "AMD": {"label": "AMD (AMD)", "group": "Acciones", "pairs": {2: ("AMDL", None), 1: ("AMD", None)}},
    # cripto: se compra la moneda (sin apalancamiento ni apuestas a la baja) y solo en el horario de la bolsa
    "BTC/USD": {"label": "Bitcoin (BTC)", "group": "Cripto", "pairs": {1: ("BTC/USD", None)}},
    "ETH/USD": {"label": "Ether (ETH)", "group": "Cripto", "pairs": {1: ("ETH/USD", None)}},
}
MARKET_SYMS = ["SPY", "QQQ", "IWM", "DIA", "SOXX", "TLT", "GLD"]  # referencias para los filtros de mercado
TIMEFRAMES = (1, 5, 15)

# ============================================================================= catálogo de operandos (panel)
# unit: "price" = nivel de precio del índice (se puede comparar con el precio y dibujar en el gráfico)
OPERANDS = {
    "price": {"label": "Precio del índice", "unit": "price", "help": "Cierre del último minuto."},
    "open": {"label": "Apertura de hoy", "unit": "price"},
    "prev_close": {"label": "Cierre de ayer", "unit": "price"},
    "day_high": {"label": "Máximo de hoy (hasta ahora)", "unit": "price"},
    "day_low": {"label": "Mínimo de hoy (hasta ahora)", "unit": "price"},
    "vwap": {"label": "VWAP del día", "unit": "price", "help": "Precio medio del día ponderado por volumen."},
    "ema": {"label": "Media exponencial (EMA)", "unit": "price", "params": [{"name": "n", "label": "velas de 1 min", "default": 20, "min": 2, "max": 500}]},
    "sma": {"label": "Media simple (SMA)", "unit": "price", "params": [{"name": "n", "label": "velas de 1 min", "default": 20, "min": 2, "max": 500}]},
    "zone_high": {"label": "Techo de la zona de ruido", "unit": "price", "help": "Apertura (o cierre de ayer) + el movimiento medio a esta hora.",
                  "params": [{"name": "days", "label": "días", "default": 14, "min": 5, "max": 60},
                             {"name": "mult", "label": "ancho ×", "default": 1.0, "min": 0.3, "max": 3, "step": 0.1}]},
    "zone_low": {"label": "Suelo de la zona de ruido", "unit": "price",
                 "params": [{"name": "days", "label": "días", "default": 14, "min": 5, "max": 60},
                            {"name": "mult", "label": "ancho ×", "default": 1.0, "min": 0.3, "max": 3, "step": 0.1}]},
    "or_high": {"label": "Máximo de los primeros minutos", "unit": "price", "help": "Rango de apertura: no existe hasta que pasan esos minutos.",
                "params": [{"name": "n", "label": "minutos", "default": 15, "min": 1, "max": 120}]},
    "or_low": {"label": "Mínimo de los primeros minutos", "unit": "price", "params": [{"name": "n", "label": "minutos", "default": 15, "min": 1, "max": 120}]},
    "rsi": {"label": "RSI", "unit": "0-100", "help": "Fuerza relativa: más de 70 = muy subido, menos de 30 = muy bajado.",
            "params": [{"name": "n", "label": "velas", "default": 14, "min": 2, "max": 100}]},
    "bb_upper": {"label": "Banda de Bollinger superior", "unit": "price", "help": "Media de N velas + K desviaciones típicas.",
                 "params": [{"name": "n", "label": "velas", "default": 20, "min": 2, "max": 200},
                            {"name": "k", "label": "desv. ×", "default": 2.0, "min": 0.5, "max": 4, "step": 0.1}]},
    "bb_lower": {"label": "Banda de Bollinger inferior", "unit": "price", "help": "Media de N velas − K desviaciones típicas.",
                 "params": [{"name": "n", "label": "velas", "default": 20, "min": 2, "max": 200},
                            {"name": "k", "label": "desv. ×", "default": 2.0, "min": 0.5, "max": 4, "step": 0.1}]},
    "macd": {"label": "MACD (línea)", "unit": "macd", "help": "EMA rápida − EMA lenta. Compárala con su señal o con 0.",
             "params": [{"name": "fast", "label": "rápida", "default": 12, "min": 2, "max": 100},
                        {"name": "slow", "label": "lenta", "default": 26, "min": 3, "max": 200},
                        {"name": "signal", "label": "señal", "default": 9, "min": 2, "max": 50}]},
    "macd_signal": {"label": "MACD (señal)", "unit": "macd", "help": "Media de la línea MACD.",
                    "params": [{"name": "fast", "label": "rápida", "default": 12, "min": 2, "max": 100},
                               {"name": "slow", "label": "lenta", "default": 26, "min": 3, "max": 200},
                               {"name": "signal", "label": "señal", "default": 9, "min": 2, "max": 50}]},
    "macd_hist": {"label": "MACD (histograma)", "unit": "macd", "help": "Línea − señal: positivo = impulso al alza.",
                  "params": [{"name": "fast", "label": "rápida", "default": 12, "min": 2, "max": 100},
                             {"name": "slow", "label": "lenta", "default": 26, "min": 3, "max": 200},
                             {"name": "signal", "label": "señal", "default": 9, "min": 2, "max": 50}]},
    "atr_pct": {"label": "ATR (tamaño medio de las velas)", "unit": "%", "help": "Rango medio de las últimas N velas, en % del precio.",
                "params": [{"name": "n", "label": "velas", "default": 14, "min": 2, "max": 100}]},
    "atr_px": {"label": "ATR en $ (velas)", "unit": "dist", "help": "Rango medio de las últimas N velas en dólares: úsalo en una fórmula (por ejemplo, apertura + 2 × ATR).",
               "params": [{"name": "n", "label": "velas", "default": 14, "min": 2, "max": 100}]},
    "pd_high": {"label": "Máximo de ayer", "unit": "price"},
    "pd_low": {"label": "Mínimo de ayer", "unit": "price"},
    "nd_high": {"label": "Máximo de los últimos días", "unit": "price", "help": "El precio más alto de los N días anteriores.",
                "params": [{"name": "n", "label": "días", "default": 20, "min": 2, "max": 250}]},
    "nd_low": {"label": "Mínimo de los últimos días", "unit": "price", "help": "El precio más bajo de los N días anteriores.",
               "params": [{"name": "n", "label": "días", "default": 20, "min": 2, "max": 250}]},
    "d_sma": {"label": "Media de los últimos días (cierres)", "unit": "price", "help": "Media de los cierres de los N días anteriores: precio por encima = tendencia al alza.",
              "params": [{"name": "n", "label": "días", "default": 50, "min": 2, "max": 250}]},
    "d_vol": {"label": "Volatilidad del índice (anual)", "unit": "%", "help": "Cuánto se ha movido el índice los N días anteriores, en % anual (20 = tranquilo, 40 = muy movido).",
              "params": [{"name": "n", "label": "días", "default": 20, "min": 5, "max": 120}]},
    "d_atr": {"label": "ATR diario", "unit": "%", "help": "Rango medio de los N días anteriores, en % del precio.",
              "params": [{"name": "n", "label": "días", "default": 14, "min": 2, "max": 100}]},
    "d_atr_px": {"label": "ATR diario en $", "unit": "dist", "help": "Rango medio de los N días anteriores en dólares: úsalo en una fórmula (por ejemplo, máximo de ayer − 0,5 × ATR diario).",
                 "params": [{"name": "n", "label": "días", "default": 14, "min": 2, "max": 100}]},
    "mkt_trend": {"label": "Tendencia del mercado", "unit": "%", "help": "Cuánto está el cierre de ayer de otro mercado por encima (+) o por debajo (−) de su media de N días, en %.",
                  "params": [{"name": "sym", "label": "de", "type": "choice", "options": MARKET_SYMS, "default": "SPY"},
                             {"name": "n", "label": "días", "default": 50, "min": 5, "max": 250}]},
    "mkt_vol": {"label": "Volatilidad del mercado (anual)", "unit": "%", "help": "Volatilidad de otro mercado los N días anteriores, en % anual. Con SPY funciona como un VIX aproximado.",
                "params": [{"name": "sym", "label": "de", "type": "choice", "options": MARKET_SYMS, "default": "SPY"},
                           {"name": "n", "label": "días", "default": 20, "min": 5, "max": 120}]},
    "pre_high": {"label": "Máximo de la pre-apertura", "unit": "price", "help": "Precio más alto de hoy entre las 4:00 y las 9:15 (antes de abrir)."},
    "pre_low": {"label": "Mínimo de la pre-apertura", "unit": "price", "help": "Precio más bajo de hoy entre las 4:00 y las 9:15."},
    "pre_chg": {"label": "Cambio en la pre-apertura", "unit": "%", "help": "Último precio de la pre-apertura (9:15) frente al cierre de ayer."},
    "pre_vol_rel": {"label": "Volumen de la pre-apertura", "unit": "×", "help": "Volumen de hoy de 4:00 a 9:15 frente a la media de los 20 días anteriores (1 = normal, 3 = mucho interés)."},
    "chg_open": {"label": "Cambio desde la apertura", "unit": "%"},
    "chg_n": {"label": "Cambio en los últimos minutos", "unit": "%", "params": [{"name": "n", "label": "minutos", "default": 15, "min": 1, "max": 390}]},
    "gap": {"label": "Hueco de apertura", "unit": "%", "help": "Apertura de hoy frente al cierre de ayer."},
    "relvol": {"label": "Volumen relativo", "unit": "×", "help": "Volumen de los últimos minutos frente a la media de esos mismos minutos en los 20 días anteriores (1 = normal).",
               "params": [{"name": "n", "label": "minutos", "default": 15, "min": 1, "max": 120}]},
    "time": {"label": "Hora (Nueva York)", "unit": "time"},
    "weekday": {"label": "Día de la semana", "unit": "weekday", "help": "1 = lunes … 5 = viernes."},
    "pos_gain": {"label": "Ganancia de la operación abierta", "unit": "%", "help": "Del ETF, desde la compra. Solo tiene sentido en las reglas de cierre."},
    "pos_minutes": {"label": "Minutos en la operación", "unit": "min", "help": "Solo tiene sentido en las reglas de cierre."},
    "number": {"label": "Un valor fijo", "unit": "number"},
    "expr": {"label": "Fórmula (A ± n × B)", "unit": "expr", "help": "Combina dos cosas: A + n×B, A − n×B, A × n×B o A ÷ n×B. Por ejemplo: apertura + 2 × ATR en $."},
}
EXPR_OPS = {"+": "+", "-": "−", "*": "×", "/": "÷"}
OPS = {">": "es mayor que", "<": "es menor que", ">=": "es mayor o igual que", "<=": "es menor o igual que",
       "crosses_above": "cruza hacia arriba", "crosses_below": "cruza hacia abajo"}
GROUPS = {"long": "Comprar (apostar a que sube) cuando", "short": "Apostar a la baja cuando",
          "exit_long": "Cerrar la compra cuando", "exit_short": "Cerrar la apuesta a la baja cuando"}
POSITION_ONLY = {"pos_gain", "pos_minutes"}
BAR_KINDS = {"ema", "sma", "rsi", "bb_upper", "bb_lower", "macd", "macd_signal", "macd_hist", "atr_pct", "atr_px"}  # usan las velas del bot (1/5/15 min)
DAY_KINDS = {"pd_high", "pd_low", "nd_high", "nd_low", "d_sma", "d_vol", "d_atr", "d_atr_px"}  # días anteriores del propio índice
MKT_KINDS = {"mkt_trend", "mkt_vol"}  # días anteriores de otro mercado
PRE_KINDS = {"pre_high", "pre_low", "pre_chg", "pre_vol_rel"}  # pre-apertura de hoy (4:00–9:15)


def default_rules() -> dict:
    return {
        "und": "QQQ", "leverage": 3, "timeframe": 1, "source": "rules",
        "eval": {"mode": "every", "every_min": 5, "times": ["10:00", "11:00", "12:00", "13:00", "14:00", "15:00"]},
        "entry_start": "09:45", "entry_end": "15:30",
        "long": {"enabled": True, "logic": "all", "conds": []},
        "short": {"enabled": True, "logic": "all", "conds": []},
        "exit_long": {"enabled": True, "logic": "any", "conds": []},
        "exit_short": {"enabled": True, "logic": "any", "conds": []},
        "protect": {"stop_loss": 0.05, "take_profit": 0.0, "trailing": 0.0, "max_hold_min": 0, "close_before_min": 5,
                    "stop_mode": "pct", "stop_atr_mult": 2.0, "breakeven_at": 0.0, "partial_tp": 0.0,
                    "partial_frac": 0.5, "be_after_partial": True, "tp_limit": False, "overnight": False, "max_days": 3},
        "entry": {"mode": "market", "level": {"kind": "vwap"}, "max_wait": 15, "limit_pct": 0.002},
        "limits": {"max_trades_day": 0, "reenter_after_stop": True, "cooldown_min": 0, "size_pct": 1.0,
                   "size_mode": "fixed", "vol_target": 0.25, "vol_days": 20},
        "filters": {"skip_fomc": False, "skip_dates": [], "skip_earnings": False, "skip_cpi": False, "skip_nfp": False},
    }


def _op(kind, **p):
    return {"kind": kind, **p}


def _c(left, op, right):
    return {"left": left, "op": op, "right": right}


TEMPLATES = {
    "blank": {"label": "En blanco", "help": "Sin condiciones: tú decides todo.", "rules": {}},
    "noise": {"label": "Zona de ruido (estudio)",
              "help": "Compra si el precio está por encima del techo de la zona y apuesta a la baja si está por debajo del suelo. Comprueba cada 30 minutos y aguanta hasta el cierre (configuración neutra del estudio, sin optimizar).",
              "rules": {"eval": {"mode": "times", "every_min": 30, "times": list(R.CHECK_TIMES)},
                        "entry_start": "09:45", "entry_end": "15:30",
                        "long": {"enabled": True, "logic": "all", "conds": [_c(_op("price"), ">", _op("zone_high", days=14, mult=1.0))]},
                        "short": {"enabled": True, "logic": "all", "conds": [_c(_op("price"), "<", _op("zone_low", days=14, mult=1.0))]}}},
    "orb": {"label": "Ruptura del rango de apertura",
            "help": "Compra si el precio supera el máximo de los primeros 15 minutos; apuesta a la baja si pierde el mínimo. Sale si vuelve al VWAP.",
            "rules": {"eval": {"mode": "every", "every_min": 1}, "entry_start": "09:45", "entry_end": "11:30",
                      "long": {"enabled": True, "logic": "all", "conds": [_c(_op("price"), "crosses_above", _op("or_high", n=15))]},
                      "short": {"enabled": True, "logic": "all", "conds": [_c(_op("price"), "crosses_below", _op("or_low", n=15))]},
                      "exit_long": {"enabled": True, "logic": "any", "conds": [_c(_op("price"), "<", _op("vwap"))]},
                      "exit_short": {"enabled": True, "logic": "any", "conds": [_c(_op("price"), ">", _op("vwap"))]},
                      "limits": {"max_trades_day": 1, "reenter_after_stop": False, "cooldown_min": 0, "size_pct": 1.0}}},
    "vwap": {"label": "Cruce del VWAP",
             "help": "Compra cuando el precio cruza el VWAP hacia arriba y apuesta a la baja cuando lo cruza hacia abajo; cierra al cruce contrario.",
             "rules": {"eval": {"mode": "every", "every_min": 5},
                       "long": {"enabled": True, "logic": "all", "conds": [_c(_op("price"), "crosses_above", _op("vwap"))]},
                       "short": {"enabled": True, "logic": "all", "conds": [_c(_op("price"), "crosses_below", _op("vwap"))]},
                       "exit_long": {"enabled": True, "logic": "any", "conds": [_c(_op("price"), "<", _op("vwap"))]},
                       "exit_short": {"enabled": True, "logic": "any", "conds": [_c(_op("price"), ">", _op("vwap"))]},
                       "limits": {"max_trades_day": 3, "reenter_after_stop": True, "cooldown_min": 15, "size_pct": 1.0}}},
    "ema": {"label": "Cruce de medias (EMA 9 / 21)",
            "help": "Compra cuando la media rápida cruza por encima de la lenta y apuesta a la baja al revés.",
            "rules": {"eval": {"mode": "every", "every_min": 5},
                      "long": {"enabled": True, "logic": "all", "conds": [_c(_op("ema", n=9), "crosses_above", _op("ema", n=21))]},
                      "short": {"enabled": True, "logic": "all", "conds": [_c(_op("ema", n=9), "crosses_below", _op("ema", n=21))]},
                      "exit_long": {"enabled": True, "logic": "any", "conds": [_c(_op("ema", n=9), "<", _op("ema", n=21))]},
                      "exit_short": {"enabled": True, "logic": "any", "conds": [_c(_op("ema", n=9), ">", _op("ema", n=21))]}}},
    "rsi": {"label": "RSI extremo (rebote)",
            "help": "Apuesta a que rebota: compra si el RSI baja de 25 y apuesta a la baja si sube de 75; cierra cuando vuelve a 50.",
            "rules": {"eval": {"mode": "every", "every_min": 5},
                      "long": {"enabled": True, "logic": "all", "conds": [_c(_op("rsi", n=14), "<", _op("number", value=25))]},
                      "short": {"enabled": True, "logic": "all", "conds": [_c(_op("rsi", n=14), ">", _op("number", value=75))]},
                      "exit_long": {"enabled": True, "logic": "any", "conds": [_c(_op("rsi", n=14), ">", _op("number", value=50))]},
                      "exit_short": {"enabled": True, "logic": "any", "conds": [_c(_op("rsi", n=14), "<", _op("number", value=50))]},
                      "protect": {"stop_loss": 0.03, "take_profit": 0.0, "trailing": 0.0, "max_hold_min": 120, "close_before_min": 5}}},
}


def _private_templates() -> None:
    """Plantillas propias de privado/estrategias.json (si existe): se añaden al catálogo del creador de bots."""
    from .strategies import private_templates
    for k, t in private_templates().items():
        TEMPLATES.setdefault(k, {"label": str(t.get("label") or k), "help": str(t.get("help") or ""), "rules": t["rules"]})


_private_templates()


def from_template(key: str, und: str = "QQQ") -> dict:
    r = default_rules()
    t = copy.deepcopy(TEMPLATES.get(key, TEMPLATES["blank"])["rules"])
    for k, v in t.items():
        r[k] = {**r[k], **v} if isinstance(r.get(k), dict) else v
    r["und"] = und if und in UNDERLYINGS else "QQQ"
    return validate(r)


# ============================================================================= validación

def _hhmm_ok(s: str, lo: int = 0, hi: int = 390) -> bool:
    try:
        return lo <= R.minute_of(s) <= hi
    except (ValueError, AttributeError):
        return False


def _clean_operand(o, allow_expr: bool = True) -> dict:
    if not isinstance(o, dict) or o.get("kind") not in OPERANDS or (o.get("kind") == "expr" and not allow_expr):
        return {"kind": "price"}
    if o["kind"] == "expr":
        try:
            m = float(o.get("m", 1))
        except (TypeError, ValueError):
            m = 1.0
        return {"kind": "expr", "a": _clean_operand(o.get("a") or {"kind": "open"}, False),
                "op": o.get("op") if o.get("op") in EXPR_OPS else "+",
                "b": _clean_operand(o.get("b") or {"kind": "atr_px"}, False), "m": round(min(1000.0, max(-1000.0, m)), 4)}
    spec = OPERANDS[o["kind"]]
    out = {"kind": o["kind"]}
    for p in spec.get("params", []):
        if p.get("type") == "choice":
            out[p["name"]] = o.get(p["name"]) if o.get(p["name"]) in p["options"] else p["default"]
            continue
        try:
            v = float(o.get(p["name"], p["default"]))
        except (TypeError, ValueError):
            v = p["default"]
        v = min(p["max"], max(p["min"], v))
        out[p["name"]] = int(round(v)) if isinstance(p["default"], int) else round(v, 3)
    if o["kind"] == "number":
        try:
            out["value"] = float(o.get("value", 0))
        except (TypeError, ValueError):
            out["value"] = 0.0
    elif o["kind"] not in POSITION_ONLY:
        try:
            ago = int(o.get("ago", 0) or 0)
        except (TypeError, ValueError):
            ago = 0
        if ago > 0:
            out["ago"] = min(390, ago)  # el valor de hace N minutos
    return out


def _clean_cond(c: dict, nested: bool = False) -> dict | None:
    """Una condición simple, o (solo en el primer nivel) un grupo {"group": {"logic", "conds"}}."""
    if not isinstance(c, dict):
        return None
    if "group" in c:
        if nested or not isinstance(c["group"], dict):
            return None
        sub = [x for x in (_clean_cond(y, True) for y in (c["group"].get("conds") or [])[:8]) if x]
        return {"group": {"logic": "all" if c["group"].get("logic") == "all" else "any", "conds": sub}} if sub else None
    out = {"left": _clean_operand(c.get("left")), "op": c.get("op") if c.get("op") in OPS else ">",
           "right": _clean_operand(c.get("right"))}
    try:
        n = int(c.get("for_n", 1) or 1)
    except (TypeError, ValueError):
        n = 1
    if n > 1 and out["op"] in (">", "<", ">=", "<="):
        out["for_n"] = min(120, n)  # tiene que cumplirse en cada uno de los últimos N minutos
    return out


def iter_conds(conds: list):
    """Las condiciones simples de una lista (entrando en los grupos)."""
    for c in conds:
        if "group" in c:
            yield from c["group"]["conds"]
        else:
            yield c


def rule_conds(rules: dict):
    """(grupo, condición simple) de todas las reglas."""
    for g in GROUPS:
        for c in iter_conds(rules[g]["conds"]):
            yield g, c


def plugin_uses(rules: dict) -> list[dict]:
    """Operandos que un plugin de Python declara que va a pedir (USES): para cargar días anteriores, etc."""
    if rules.get("source") != "python":
        return []
    from . import plugins
    out = []
    for u in plugins.info((rules.get("plugin") or {}).get("name", "")).get("uses") or []:
        try:
            out.append(_clean_operand(u, allow_expr=False))
        except Exception:  # noqa: BLE001
            pass
    return out


def iter_operands(c: dict):
    for o in (c["left"], c["right"]):
        yield o
        if o["kind"] == "expr":
            yield o["a"]
            yield o["b"]


def unit_of(o: dict) -> str:
    return unit_of(o["a"]) if o["kind"] == "expr" else OPERANDS[o["kind"]]["unit"]


def validate(d: dict) -> dict:
    """Limpia y ajusta a su rango todo lo que llegue del panel. Nunca lanza: lo inválido vuelve al valor por defecto."""
    base = default_rules()
    d = d or {}
    r = copy.deepcopy(base)
    r["und"] = d.get("und") if d.get("und") in UNDERLYINGS else base["und"]
    pairs = UNDERLYINGS[r["und"]]["pairs"]
    try:
        lev = int(d.get("leverage", 3))
    except (TypeError, ValueError):
        lev = 3
    r["leverage"] = lev if lev in pairs else max(pairs)
    try:
        tf = int(d.get("timeframe", 1))
    except (TypeError, ValueError):
        tf = 1
    r["timeframe"] = tf if tf in TIMEFRAMES else 1
    r["source"] = d.get("source") if d.get("source") in ("webhook", "python") else "rules"
    if r["source"] == "python":  # estrategia en un archivo .py (qqqbots/plugins.py)
        from . import plugins
        pl = d.get("plugin") or {}
        name = str(pl.get("name") or "")
        if not plugins.NAME_RE.fullmatch(name):
            name = next(iter(plugins.files()), "")
        r["plugin"] = {"name": name, "params": plugins.clean_params(name, pl.get("params")) if name else {}}
    ev = d.get("eval") or {}
    r["eval"]["mode"] = "times" if ev.get("mode") == "times" else "every"
    try:
        r["eval"]["every_min"] = int(ev.get("every_min", 5))
    except (TypeError, ValueError):
        r["eval"]["every_min"] = 5
    if r["eval"]["every_min"] not in (1, 2, 5, 10, 15, 30, 60):
        r["eval"]["every_min"] = 5
    if r["eval"]["every_min"] % r["timeframe"]:  # con velas de 5/15 min se decide al cerrar cada vela
        r["eval"]["every_min"] = r["timeframe"]
    times = [t for t in (ev.get("times") or []) if t in R.CHECK_TIMES]
    r["eval"]["times"] = sorted(set(times), key=R.minute_of) or base["eval"]["times"]
    for k in ("entry_start", "entry_end"):
        v = str(d.get(k, base[k]))
        if _hhmm_ok(v, 1, 389):
            h, m = (int(x) for x in v.split(":"))
            r[k] = f"{h:02d}:{m:02d}"
    if R.minute_of(r["entry_end"]) <= R.minute_of(r["entry_start"]):
        r["entry_start"], r["entry_end"] = base["entry_start"], base["entry_end"]
    for g in GROUPS:
        src = d.get(g) or {}
        r[g]["enabled"] = bool(src.get("enabled", base[g]["enabled"]))
        r[g]["logic"] = "any" if src.get("logic") == "any" else "all"
        r[g]["conds"] = [x for x in (_clean_cond(c) for c in (src.get("conds") or [])[:12]) if x]
    p, bp = d.get("protect") or {}, base["protect"]
    rng = {"stop_loss": (0, 0.5), "take_profit": (0, 2.0), "trailing": (0, 0.5), "max_hold_min": (0, 390),
           "close_before_min": (1, 30), "stop_atr_mult": (0.2, 10.0), "breakeven_at": (0, 2.0), "partial_tp": (0, 2.0),
           "partial_frac": (0.1, 0.9), "max_days": (1, 20)}
    r["protect"]["stop_mode"] = "atr" if p.get("stop_mode") == "atr" else "pct"
    r["protect"]["be_after_partial"] = bool(p.get("be_after_partial", True))
    from .config import is_crypto
    crypto = is_crypto(r["und"])
    r["protect"]["tp_limit"] = bool(p.get("tp_limit", False)) and not crypto
    r["protect"]["overnight"] = bool(p.get("overnight", False))
    en = d.get("entry") or {}
    r["entry"]["mode"] = en.get("mode") if en.get("mode") == "pullback" or (en.get("mode") == "limit" and not crypto) else "market"
    try:
        r["entry"]["limit_pct"] = round(min(0.05, max(0.0005, float(en.get("limit_pct", 0.002)))), 4)
    except (TypeError, ValueError):
        r["entry"]["limit_pct"] = 0.002
    r["entry"]["level"] = _clean_operand(en.get("level") or {"kind": "vwap"})
    try:
        r["entry"]["max_wait"] = min(120, max(1, int(en.get("max_wait", 15))))
    except (TypeError, ValueError):
        r["entry"]["max_wait"] = 15
    for k, (lo, hi) in rng.items():
        try:
            v = float(p.get(k, bp[k]))
        except (TypeError, ValueError):
            v = bp[k]
        v = min(hi, max(lo, v))
        r["protect"][k] = int(round(v)) if isinstance(bp[k], int) else round(v, 4)
    li, bl = d.get("limits") or {}, base["limits"]
    for k, (lo, hi) in {"max_trades_day": (0, 20), "cooldown_min": (0, 390), "size_pct": (0.05, 1.0)}.items():
        try:
            v = float(li.get(k, bl[k]))
        except (TypeError, ValueError):
            v = bl[k]
        v = min(hi, max(lo, v))
        r["limits"][k] = int(round(v)) if isinstance(bl[k], int) else round(v, 4)
    r["limits"]["reenter_after_stop"] = bool(li.get("reenter_after_stop", bl["reenter_after_stop"]))
    r["limits"]["size_mode"] = "vol" if li.get("size_mode") == "vol" else "fixed"
    for k, (lo, hi) in {"vol_target": (0.02, 1.0), "vol_days": (5, 60)}.items():
        try:
            v = float(li.get(k, bl[k]))
        except (TypeError, ValueError):
            v = bl[k]
        v = min(hi, max(lo, v))
        r["limits"][k] = int(round(v)) if isinstance(bl[k], int) else round(v, 4)
    fi = d.get("filters") or {}
    r["filters"]["skip_fomc"] = bool(fi.get("skip_fomc", False))
    for k in ("skip_earnings", "skip_cpi", "skip_nfp"):
        r["filters"][k] = bool(fi.get(k, False))
    dates = []
    for x in (fi.get("skip_dates") or [])[:300]:
        try:
            dates.append(date.fromisoformat(str(x).strip()).isoformat())
        except ValueError:
            pass
    r["filters"]["skip_dates"] = sorted(set(dates))
    if pairs[r["leverage"]][1] is None:  # este mercado no tiene ETF inverso con ese apalancamiento: solo compras
        r["short"]["enabled"] = False
        r["exit_short"]["enabled"] = False
    return r


def for_market(rules: dict, und: str) -> dict:
    """Las mismas reglas en otro mercado: el apalancamiento más parecido que haya allí."""
    pairs = UNDERLYINGS[und]["pairs"]
    lev = min(pairs, key=lambda x: (abs(x - rules.get("leverage", 3)), x))
    return validate({**copy.deepcopy(rules), "und": und, "leverage": lev})


def needed_history(rules: dict) -> int:
    """Días de historia que necesitan los indicadores (zona de ruido, volumen relativo)."""
    n = 1
    ops = [o for _, c in rule_conds(rules) for o in iter_operands(c)] + plugin_uses(rules)
    if rules.get("source") == "python":
        n = 20  # un plugin puede pedir cualquier indicador: historia de sobra
    for o in ops:
        if o["kind"] in ("zone_high", "zone_low"):
            n = max(n, o["days"])
        if o["kind"] == "relvol":
            n = max(n, 20)
    if rules["limits"].get("size_mode") == "vol":
        n = max(n, rules["limits"]["vol_days"] + 1)
    return n


def daily_needs(rules: dict) -> tuple[bool, set, bool]:
    """¿Usa días anteriores del propio índice? ¿De qué otros mercados? ¿La pre-apertura?"""
    own, mkt, pre = False, set(), False
    ops = [o for _, c in rule_conds(rules) for o in iter_operands(c)] + plugin_uses(rules)
    lvl = (rules.get("entry") or {}).get("level")
    if lvl and rules["entry"]["mode"] == "pullback":
        ops += [lvl] + ([lvl["a"], lvl["b"]] if lvl["kind"] == "expr" else [])
    for o in ops:
        if o["kind"] in DAY_KINDS:
            own = True
        elif o["kind"] in MKT_KINDS:
            mkt.add(o["sym"])
        elif o["kind"] in PRE_KINDS:
            pre = True
    if rules["protect"].get("stop_mode") == "atr":
        own = True
    return own, mkt, pre


def eval_minutes(rules: dict, session_min: int = 390) -> list[int]:
    """Minutos desde las 9:30 (cierre de la vela) en los que se comprueban las reglas."""
    ev = rules["eval"]
    if ev["mode"] == "times":
        return sorted({R.minute_of(t) for t in ev["times"] if 0 < R.minute_of(t) < session_min})
    step = ev["every_min"]
    return list(range(step, session_min, step))


# ============================================================================= textos

def operand_text(o: dict) -> str:
    t = _operand_text(o)
    return f"{t} (hace {o['ago']} min)" if o.get("ago") else t


def _operand_text(o: dict) -> str:
    k = o["kind"]
    if k == "expr":
        b = operand_text(o["b"])
        mb = b if o["m"] == 1 else f"{o['m']:g} × {b}"
        return f"[{operand_text(o['a'])} {EXPR_OPS[o['op']]} {mb}]"
    if k == "atr_px":
        return f"ATR en $ ({o['n']} velas)"
    if k == "d_atr_px":
        return f"ATR diario en $ ({o['n']} días)"
    if k == "number":
        return f"{o['value']:g}"
    if k in ("ema", "sma"):
        return f"{k.upper()} {o['n']}"
    if k == "rsi":
        return f"RSI {o['n']}"
    if k in ("zone_high", "zone_low"):
        return f"{OPERANDS[k]['label'].lower()} ({o['days']} días ×{o['mult']:g})"
    if k in ("or_high", "or_low"):
        return f"{'máximo' if k == 'or_high' else 'mínimo'} de los primeros {o['n']} min"
    if k in ("chg_n", "relvol"):
        return f"{OPERANDS[k]['label'].lower()} ({o['n']} min)"
    if k in ("bb_upper", "bb_lower"):
        return f"Bollinger {'superior' if k == 'bb_upper' else 'inferior'} ({o['n']}, {o['k']:g})"
    if k in ("macd", "macd_signal", "macd_hist"):
        return f"{OPERANDS[k]['label']} {o['fast']}/{o['slow']}/{o['signal']}"
    if k == "atr_pct":
        return f"ATR {o['n']} velas"
    if k in ("nd_high", "nd_low", "d_sma", "d_vol", "d_atr"):
        return f"{OPERANDS[k]['label'].lower()} ({o['n']} días)"
    if k in MKT_KINDS:
        return f"{OPERANDS[k]['label'].lower()} {o['sym']} ({o['n']} días)"
    return OPERANDS[k]["label"].lower()


def cond_text(c: dict) -> str:
    if "group" in c:
        j = " Y " if c["group"]["logic"] == "all" else " O "
        return "(" + j.join(cond_text(x) for x in c["group"]["conds"]) + ")"
    right = c["right"]
    if c["left"]["kind"] == "time" and right["kind"] == "number":
        v = int(right["value"])
        rt = f"las {v // 60}:{v % 60:02d}"
    elif OPERANDS[c["left"]["kind"]]["unit"] == "%" and right["kind"] == "number":
        rt = f"{right['value']:g} %"
    else:
        rt = operand_text(right)
    return f"{operand_text(c['left'])} {OPS[c['op']]} {rt}" + (f" durante {c['for_n']} min" if c.get("for_n") else "")


def describe(rules: dict) -> str:
    bull, bear = UNDERLYINGS[rules["und"]]["pairs"][rules["leverage"]]
    ev = rules["eval"]
    when = f"a las {', '.join(ev['times'])}" if ev["mode"] == "times" else f"cada {ev['every_min']} min"
    tf = rules.get("timeframe", 1)
    if rules.get("source") == "webhook":
        p = rules["protect"]
        prot = [f"stop −{p['stop_loss'] * 100:g} %" if p["stop_loss"] else "", f"take profit +{p['take_profit'] * 100:g} %" if p["take_profit"] else "",
                f"trailing −{p['trailing'] * 100:g} %" if p["trailing"] else ""]
        eod = (f"puede mantener la operación hasta {p['max_days']} {'día' if p['max_days'] == 1 else 'días'} más" if p["overnight"]
               else f"vende {p['close_before_min']} min antes del cierre")
        return (f"Opera {bull}{' / ' + bear if bear else ''} cuando llegan señales de TradingView (alertas). "
                f"Protección: " + ", ".join(x for x in prot if x) + ("; " if any(prot) else "") + eod + ".")
    parts = [f"Mira {rules['und']} {when}{f' con velas de {tf} min' if tf > 1 else ''} "
             f"(entradas de {rules['entry_start']} a {rules['entry_end']})."]
    if rules.get("source") == "python":
        pl = rules.get("plugin") or {}
        ps = ", ".join(f"{k} {v:g}" for k, v in (pl.get("params") or {}).items())
        parts.append(f"Decide el código Python «{pl.get('name', '')}»{f' ({ps})' if ps else ''}: compra con {bull}"
                     + (f" y apuesta a la baja con {bear}." if bear else "."))
    for g, etf in ((("long", bull), ("short", bear)) if rules.get("source") != "python" else ()):
        grp = rules[g]
        if etf is None:
            continue
        if grp["enabled"] and grp["conds"]:
            j = " Y " if grp["logic"] == "all" else " O "
            parts.append(f"{'Compra' if g == 'long' else 'Apuesta a la baja con'} {etf} si {j.join(cond_text(c) for c in grp['conds'])}.")
    for g in (("exit_long", "exit_short") if rules.get("source") != "python" else ()):
        grp = rules[g]
        if grp["enabled"] and grp["conds"]:
            j = " Y " if grp["logic"] == "all" else " O "
            parts.append(f"{'Cierra la compra' if g == 'exit_long' else 'Cierra la apuesta a la baja'} si {j.join(cond_text(c) for c in grp['conds'])}.")
    p = rules["protect"]
    prot = [f"stop −{p['stop_loss'] * 100:g} %" if p["stop_loss"] else "", f"take profit +{p['take_profit'] * 100:g} %" if p["take_profit"] else "",
            f"trailing −{p['trailing'] * 100:g} %" if p["trailing"] else "", f"máx. {p['max_hold_min']} min" if p["max_hold_min"] else ""]
    if p.get("stop_mode") == "atr":
        prot[0] = f"stop a {p['stop_atr_mult']:g} × ATR diario"
    if p.get("breakeven_at"):
        prot.append(f"stop a precio de compra al ganar +{p['breakeven_at'] * 100:g} %")
    if p.get("partial_tp"):
        prot.append(f"vende el {p['partial_frac'] * 100:g} % al ganar +{p['partial_tp'] * 100:g} %"
                    + (" y sube el stop a precio de compra" if p.get("be_after_partial") else ""))
    if p.get("tp_limit") and p["take_profit"]:
        prot.append("objetivo con orden límite")
    if p.get("overnight"):
        eod = (f"puede mantenerla de un día para otro, hasta {p['max_days']} {'día' if p['max_days'] == 1 else 'días'} después de comprar "
               f"(ese día vende {p['close_before_min']} min antes del cierre)")
    else:
        eod = f"vende {p['close_before_min']} min antes del cierre"
    parts.append("Protección: " + ", ".join(x for x in prot if x) + ("; " if any(prot) else "") + eod + ".")
    en = rules.get("entry") or {}
    if en.get("mode") == "limit":
        parts.append(f"Compra con orden límite un {en['limit_pct'] * 100:g} % por debajo del precio de ese momento; si no entra en {en['max_wait']} min, la quita.")
    if en.get("mode") == "pullback":
        parts.append(f"Tras la señal espera hasta {en['max_wait']} min a que el precio vuelva a {operand_text(en['level'])} para entrar.")
    li, fi = rules["limits"], rules.get("filters") or {}
    if li.get("size_mode") == "vol":
        parts.append(f"Tamaño ajustado a una volatilidad del {li['vol_target'] * 100:g} % ({li['vol_days']} días).")
    skip = (["los días de reunión de la Fed"] if fi.get("skip_fomc") else []) + (
        ["los días de resultados"] if fi.get("skip_earnings") else []) + (
        ["los días del IPC"] if fi.get("skip_cpi") else []) + (["los días del informe de empleo"] if fi.get("skip_nfp") else []) + (
        [f"{len(fi['skip_dates'])} fecha(s) elegidas"] if fi.get("skip_dates") else [])
    if skip:
        parts.append("No abre operaciones " + " ni ".join(skip) + ".")
    if bear is None:
        parts.append("Este mercado no tiene ETF inverso con este apalancamiento: solo compras.")
    return " ".join(parts)


def issues(rules: dict) -> list[dict]:
    """Avisos de reglas que no tienen sentido (no impiden guardar), con el paso del editor donde se arreglan:
    [{"step", "level": "error" | "aviso", "text"}]. Los "error" hacen que no opere o que una condición no sirva."""
    out: list[dict] = []

    def add(step, text, level="error"):
        out.append({"step": step, "level": level, "text": text})

    src = rules.get("source")
    if src == "python":
        from . import plugins
        name = (rules.get("plugin") or {}).get("name", "")
        m = plugins.load(name) if name else "no hay ningún plugin: pon un archivo .py en privado/python/"
        if isinstance(m, str):
            add("bot", m[0].upper() + m[1:] + ".")
    if src == "rules" or not src:
        if not any(rules[g]["enabled"] and rules[g]["conds"] for g in ("long", "short")):
            add("reglas", "No hay ninguna regla para abrir operaciones: el bot nunca operará.")
        for g, c in rule_conds(rules):
            step = "salida" if g.startswith("exit") else "reglas"
            if g in ("long", "short") and (c["left"]["kind"] in POSITION_ONLY or c["right"]["kind"] in POSITION_ONLY):
                add(step, f"'{GROUPS[g]}' usa datos de la operación abierta: al abrir todavía no hay operación, así que nunca se cumplirá.")
            lu, ru = unit_of(c["left"]), unit_of(c["right"])
            if "number" not in (lu, ru) and lu != ru:
                add(step, f"'{cond_text(c)}' compara cosas de distinto tipo ({lu} con {ru}).")
            if c["left"] == c["right"]:
                add(step, f"'{cond_text(c)}' compara una cosa consigo misma.", "aviso")
        for g in ("long", "short", "exit_long", "exit_short"):
            if rules[g]["conds"] and not rules[g]["enabled"]:
                add("salida" if g.startswith("exit") else "reglas", f"'{GROUPS[g]}' tiene condiciones pero está apagada.", "aviso")
    if src != "webhook":
        lvl = (rules.get("entry") or {}).get("level")
        if (rules.get("entry") or {}).get("mode") == "pullback" and lvl and unit_of(lvl) != "price":
            add("reglas", "El nivel de la entrada con retroceso tiene que ser un precio (VWAP, media, apertura…).")
        a, b = rules["entry_start"], rules["entry_end"]
        if a >= b:
            add("cuando", "El horario para abrir operaciones está vacío: la hora de inicio es igual o posterior a la de fin.")
        elif rules["eval"]["mode"] == "times" and not any(a <= t <= b for t in rules["eval"]["times"]):
            add("cuando", "Ninguna de las horas elegidas cae dentro del horario para abrir: el bot nunca operará.")
    p = rules["protect"]
    if not p["stop_loss"] and not p["trailing"] and p.get("stop_mode") != "atr":
        add("salida", "No tiene ningún stop: una operación puede perder mucho antes de cerrarse.", "aviso")
    if p.get("tp_limit") and not p["take_profit"]:
        add("salida", "La orden límite de venta necesita un objetivo de ganancia: sin él no hace nada.", "aviso")
    if p.get("overnight"):
        if rules["leverage"] > 1:
            add("salida", f"Mantener de un día para otro un ETF {rules['leverage']}x: se desgasta con los vaivenes y por la noche no hay stop que valga, puede abrir muy por debajo.", "aviso")
        else:
            add("salida", "Mantener de un día para otro: con la bolsa cerrada ningún stop funciona, puede abrir muy por debajo.", "aviso")
        if rules["limits"]["size_pct"] > 0.5:
            add("salida", "Con todo el capital dentro y la bolsa cerrada, una mala noticia pega de lleno: baja el tamaño si vas a mantener.", "aviso")
    if p["take_profit"] and p["partial_tp"] and p["partial_tp"] >= p["take_profit"]:
        add("salida", "La venta parcial está igual o más lejos que el objetivo: nunca se hará.", "aviso")
    return out


def problems(rules: dict) -> list[str]:
    """Solo los avisos graves, en texto."""
    return [x["text"] for x in issues(rules) if x["level"] == "error"]


# ============================================================================= indicadores del día (sin mirar el futuro)

class DayCtx:
    """Series minuto a minuto del índice para un día. c/h/l/v: listas por minuto desde las 9:30 (ya rellenadas);
    warm_c: cierres de 1 min anteriores (para medias y RSI); hist: días anteriores (noise.Day) para zona y volumen."""

    def __init__(self, day: date, c, h, l, v, warm_c, op: float, pc: float, hist: list, tf: int = 1, dctx=None):
        self.day, self.c, self.h, self.l, self.v = day, c, h, l, v
        self.warm_c, self.op, self.pc, self.hist = warm_c or [], op, pc, hist or []
        self.m = len(c)
        self.tf = tf if tf in TIMEFRAMES else 1
        self.dctx = dctx  # DailyCtx: días anteriores del índice y de otros mercados (o None)
        self._cache: dict = {}

    # velas de `tf` minutos: una vela está completa al cerrar su último minuto
    def _bars(self):
        if "_bars" not in self._cache:
            tf, m = self.tf, self.m
            if tf == 1:
                self._cache["_bars"] = (list(self.warm_c), list(self.c), list(self.h), list(self.l))
            else:
                nb = m // tf
                bc = [self.c[(j + 1) * tf - 1] for j in range(nb)]
                bh = [max(self.h[j * tf:(j + 1) * tf]) for j in range(nb)]
                bl = [min(self.l[j * tf:(j + 1) * tf]) for j in range(nb)]
                w = self.warm_c[len(self.warm_c) % tf:]
                wc = w[tf - 1::tf]
                self._cache["_bars"] = (wc, bc, bh, bl)
        return self._cache["_bars"]

    def _to_minutes(self, s: list, w: int) -> list:
        """Serie por vela (con `w` velas de calentamiento delante) -> valor por minuto (el de la última vela cerrada)."""
        out = []
        for i in range(self.m):
            b = (i + 1) // self.tf - 1 + w
            out.append(s[b] if 0 <= b < len(s) else None)
        return out

    def at(self, kind: str, i: int, **params):
        """Valor de un indicador en el minuto i: ctx.at("ema", i, n=9). Para los plugins de Python."""
        o = {"kind": kind, **params}
        s = self.series(o) if kind in OPERANDS else []
        return s[i] if 0 <= i < len(s) else None

    def series(self, o: dict) -> list:
        key = json.dumps(o, sort_keys=True)
        if key not in self._cache:
            self._cache[key] = self._compute(o)
        return self._cache[key]

    def _compute(self, o: dict) -> list:
        k, m, c = o["kind"], self.m, self.c
        if k == "price":
            return list(c)
        if k == "open":
            return [self.op] * m
        if k == "prev_close":
            return [self.pc] * m
        if k == "number":
            return [o["value"]] * m
        if k == "time":
            return [570 + i + 1 for i in range(m)]
        if k == "weekday":
            return [self.day.isoweekday()] * m
        if k == "gap":
            return [(self.op / self.pc - 1) * 100 if self.pc else None] * m
        if k == "chg_open":
            return [(x / self.op - 1) * 100 if self.op else None for x in c]
        if k == "chg_n":
            n = o["n"]
            return [(c[i] / c[i - n] - 1) * 100 if i >= n and c[i - n] else None for i in range(m)]
        if k in ("day_high", "day_low"):
            out, best = [], None
            for x in (self.h if k == "day_high" else self.l):
                best = x if best is None else (max(best, x) if k == "day_high" else min(best, x))
                out.append(best)
            return out
        if k in ("or_high", "or_low"):
            n = o["n"]
            if m < n:
                return [None] * m
            lvl = max(self.h[:n]) if k == "or_high" else min(self.l[:n])
            return [None] * (n - 1) + [lvl] * (m - n + 1)
        if k == "vwap":
            out, pv, vv = [], 0.0, 0.0
            for i in range(m):
                if self.v[i] > 0:
                    pv += (self.h[i] + self.l[i] + c[i]) / 3 * self.v[i]
                    vv += self.v[i]
                out.append(pv / vv if vv else self.op)
            return out
        if k == "expr":
            a, b, op, mm = self.series(o["a"]), self.series(o["b"]), o["op"], o["m"]
            out = []
            for i in range(m):
                x = a[i] if i < len(a) else None
                y = b[i] if i < len(b) else None
                if x is None or y is None:
                    out.append(None)
                elif op == "+":
                    out.append(x + mm * y)
                elif op == "-":
                    out.append(x - mm * y)
                elif op == "*":
                    out.append(x * mm * y)
                else:
                    out.append(x / (mm * y) if mm * y else None)
            return out
        if k in DAY_KINDS or k in MKT_KINDS or k in PRE_KINDS:
            return [self.dctx.value(o) if self.dctx else None] * m
        wc, bc, bh, bl = self._bars()
        full = list(wc) + list(bc)
        w = len(wc)
        if k == "ema":
            n = o["n"]
            out = _ema(full, n)
            return self._to_minutes(out, w) if len(full) >= n else [None] * m
        if k == "sma":
            return self._to_minutes(_sma(full, o["n"]), w)
        if k in ("bb_upper", "bb_lower"):
            n, kk, out = o["n"], o["k"], []
            for i in range(len(full)):
                if i < n - 1:
                    out.append(None)
                    continue
                win = full[i - n + 1: i + 1]
                mu = sum(win) / n
                sd = (sum((x - mu) ** 2 for x in win) / n) ** 0.5
                out.append(mu + kk * sd if k == "bb_upper" else mu - kk * sd)
            return self._to_minutes(out, w)
        if k in ("macd", "macd_signal", "macd_hist"):
            if len(full) < o["slow"]:
                return [None] * m
            line = [a - b for a, b in zip(_ema(full, o["fast"]), _ema(full, o["slow"]))]
            sig = _ema(line, o["signal"])
            out = line if k == "macd" else sig if k == "macd_signal" else [a - b for a, b in zip(line, sig)]
            return self._to_minutes(out, w)
        if k in ("atr_pct", "atr_px"):
            n, out, atr, prev = o["n"], [], None, (wc[-1] if wc else None)
            scale = (lambda a, c_: a / c_ * 100 if c_ else None) if k == "atr_pct" else (lambda a, c_: a)
            for j in range(len(bc)):
                tr = bh[j] - bl[j] if prev is None else max(bh[j] - bl[j], abs(bh[j] - prev), abs(bl[j] - prev))
                prev = bc[j]
                if j < n - 1:
                    atr = (atr or 0.0) + tr / n
                    out.append(None)
                elif j == n - 1:
                    atr = (atr or 0.0) + tr / n
                    out.append(scale(atr, bc[j]))
                else:
                    atr = (atr * (n - 1) + tr) / n
                    out.append(scale(atr, bc[j]))
            return self._to_minutes(out, 0)
        if k == "rsi":
            n, out, ag, al = o["n"], [], None, None
            for i in range(len(full)):
                if i == 0:
                    out.append(None)
                    continue
                d = full[i] - full[i - 1]
                g, lo = max(d, 0.0), max(-d, 0.0)
                if i <= n:
                    ag = (ag or 0.0) + g / n
                    al = (al or 0.0) + lo / n
                    out.append(None if i < n else (100.0 if al == 0 else 100 - 100 / (1 + ag / al)))
                else:
                    ag = (ag * (n - 1) + g) / n
                    al = (al * (n - 1) + lo) / n
                    out.append(100.0 if al == 0 else 100 - 100 / (1 + ag / al))
            return self._to_minutes(out, w)
        if k in ("zone_high", "zone_low"):
            return _LazyZone(self, o)
        if k == "relvol":
            n, hist, out = o["n"], self.hist[-20:], []
            for i in range(m):
                if i < n - 1:
                    out.append(None)
                    continue
                cur = sum(self.v[i - n + 1: i + 1])
                past = [sum((h.v[j] or 0) for j in range(i - n + 1, i + 1)) for h in hist if i < h.n]
                avg = sum(past) / len(past) if past else 0
                out.append(cur / avg if avg > 0 else None)
            return out
        return [None] * m


def _ema(xs: list, n: int) -> list:
    a, e, out = 2 / (n + 1), None, []
    for x in xs:
        e = x if e is None else e + a * (x - e)
        out.append(e)
    return out


def _sma(xs: list, n: int) -> list:
    out, s = [], 0.0
    for i, x in enumerate(xs):
        s += x
        if i >= n:
            s -= xs[i - n]
        out.append(s / n if i >= n - 1 else None)
    return out


class DailyCtx:
    """Valores de días anteriores (fijos durante el día) del propio índice y de otros mercados. Las velas diarias
    están ajustadas; los niveles de precio se reescalan al precio sin ajustar de ayer (`raw_pc`)."""

    def __init__(self, day: date, und, raw_pc: float | None, mkt: dict | None = None, pre=None):
        self.day, self.und, self.raw_pc, self.mkt, self.pre = day, und, raw_pc, mkt or {}, pre

    def value(self, o: dict):
        from .market import realized_vol
        k = o["kind"]
        if k in PRE_KINDS:  # precios sin ajustar, como las velas de 1 minuto
            x = self.pre.get(self.day) if self.pre else None
            if not x:
                return None
            hi, lo, last, vol = x
            if k == "pre_high":
                return hi
            if k == "pre_low":
                return lo
            if k == "pre_chg":
                return (last / self.raw_pc - 1) * 100 if self.raw_pc else None
            vs = [v for v in self.pre.prev_vols(self.day, 20) if v]
            return vol / (sum(vs) / len(vs)) if len(vs) >= 5 else None
        if k in MKT_KINDS:
            s = self.mkt.get(o["sym"])
            if not s:
                return None
            i, n = s.before(self.day), o["n"]
            if k == "mkt_trend":
                if i < n:
                    return None
                ma = sum(s.c[i - n:i]) / n
                return (s.c[i - 1] / ma - 1) * 100 if ma else None
            v = realized_vol(s.c[max(0, i - n - 1):i], n)
            return v * 100 if v else None
        s = self.und
        if not s:
            return None
        i = s.before(self.day)
        if not i:
            return None
        scale = self.raw_pc / s.c[i - 1] if self.raw_pc and s.c[i - 1] else 1.0
        n = o.get("n", 1)
        if k == "pd_high":
            return s.h[i - 1] * scale
        if k == "pd_low":
            return s.l[i - 1] * scale
        if i < n:
            return None
        if k == "nd_high":
            return max(s.h[i - n:i]) * scale
        if k == "nd_low":
            return min(s.l[i - n:i]) * scale
        if k == "d_sma":
            return sum(s.c[i - n:i]) / n * scale
        if k == "d_vol":
            v = realized_vol(s.c[max(0, i - n - 1):i], n)
            return v * 100 if v else None
        if k in ("d_atr", "d_atr_px"):
            trs = [max(s.h[j] - s.l[j], abs(s.h[j] - s.c[j - 1]), abs(s.l[j] - s.c[j - 1])) for j in range(max(1, i - n), i)]
            if not trs or not s.c[i - 1]:
                return None
            atr = sum(trs) / len(trs)
            return atr / s.c[i - 1] * 100 if k == "d_atr" else atr * scale
        return None


class _LazyZone:
    """Techo/suelo de la zona minuto a minuto, calculado solo en los minutos que se consultan (misma media que
    noise_rules.zone). Se comporta como una lista."""

    def __init__(self, ctx: DayCtx, o: dict):
        self.ctx, self.o, self.memo = ctx, o, {}
        self.hist = [_moves(h) for h in ctx.hist[-o["days"]:]]
        self.need = max(3, o["days"] // 2)

    def __len__(self):
        return self.ctx.m

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[j] for j in range(*i.indices(len(self)))]
        if i not in self.memo:
            vals = [mv[i] for mv in self.hist if i < len(mv) and mv[i] is not None]
            if len(vals) < self.need:
                self.memo[i] = None
            else:
                c, s = self.ctx, sum(vals) / len(vals) * self.o["mult"]
                lo_, hi_ = min(c.op, c.pc or c.op), max(c.op, c.pc or c.op)
                self.memo[i] = hi_ * (1 + s) if self.o["kind"] == "zone_high" else lo_ * (1 - s)
        return self.memo[i]

    def __iter__(self):
        return (self[i] for i in range(len(self)))


def _moves(h) -> list:
    """|cierre del minuto / apertura − 1| de cada minuto de un día pasado (se guarda en el propio día)."""
    mv = getattr(h, "_mv", None)
    if mv is None:
        op = h.open
        mv = []
        for i in range(h.n):
            x = h.close_at(i)
            mv.append(abs(x / op - 1) if op and x else None)
        h._mv = mv
    return mv


def _value(ctx: DayCtx, o: dict, i: int, pos: dict | None):
    if o["kind"] == "pos_gain":
        return pos["gain_pct"] * 100 if pos else None
    if o["kind"] == "pos_minutes":
        return pos["minutes"] if pos else None
    s = ctx.series(o)
    i -= o.get("ago", 0)
    return s[i] if 0 <= i < len(s) else None


def cond_true(ctx: DayCtx, c: dict, i: int, pos: dict | None = None) -> bool:
    if "group" in c:
        res = (cond_true(ctx, x, i, pos) for x in c["group"]["conds"])
        return all(res) if c["group"]["logic"] == "all" else any(res)
    if c.get("for_n", 1) > 1:  # "durante N minutos": se cumple en cada uno de los últimos N
        return all(_cond_now(ctx, c, i - j, pos) for j in range(c["for_n"])) if i - c["for_n"] + 1 >= 0 else False
    return _cond_now(ctx, c, i, pos)


def _cond_now(ctx: DayCtx, c: dict, i: int, pos: dict | None = None) -> bool:
    a, b = _value(ctx, c["left"], i, pos), _value(ctx, c["right"], i, pos)
    if a is None or b is None:
        return False
    op = c["op"]
    if op == ">":
        return a > b
    if op == "<":
        return a < b
    if op == ">=":
        return a >= b
    if op == "<=":
        return a <= b
    if i < 1:
        return False
    pa, pb = _value(ctx, c["left"], i - 1, pos), _value(ctx, c["right"], i - 1, pos)
    if pa is None or pb is None:
        return False
    return (pa <= pb and a > b) if op == "crosses_above" else (pa >= pb and a < b)


def group_true(ctx: DayCtx, g: dict, i: int, pos: dict | None = None) -> bool:
    if not g["enabled"] or not g["conds"]:
        return False
    res = (cond_true(ctx, c, i, pos) for c in g["conds"])
    return all(res) if g["logic"] == "all" else any(res)


def decide(rules: dict, ctx: DayCtx, i: int, pos: dict | None, state: dict) -> list[tuple[str, str]]:
    """Acciones en una comprobación (vela i). pos = {"side","gain_pct","minutes"} o None.
    state = {"trades": n, "stopped": bool, "last_exit_min": minuto o None}."""
    out: list[tuple[str, str]] = []
    plug = rules.get("source") == "python"
    if plug:  # decide un archivo .py (plugins.py); horario, filtros y límites son los del bot
        from . import plugins
        sig, why = plugins.signal(rules, ctx, i, pos)
    if pos:
        if plug:
            mine = "long" if pos["side"] == "CALL" else "short"
            exit_now = sig == "close" or (sig in ("long", "short") and sig != mine)
        else:
            g = rules["exit_long"] if pos["side"] == "CALL" else rules["exit_short"]
            exit_now = group_true(ctx, g, i, pos)
        if exit_now:
            out.append(("close", "Rule exit"))
            pos = None
            if plug and sig == "close":
                return out
        else:
            return [("hold", "")]
    t = i + 1
    if not (R.minute_of(rules["entry_start"]) <= t <= R.minute_of(rules["entry_end"])):
        return out + [("idle", "fuera del horario de entradas")]
    if plug:
        lg = sig == "long" and rules["long"]["enabled"]
        sh = sig == "short" and rules["short"]["enabled"]
        if not (lg or sh):
            return out + [("idle", why or "el plugin no da señal")]
    else:
        lg, sh = group_true(ctx, rules["long"], i), group_true(ctx, rules["short"], i)
    if not (lg or sh):
        return out + [("idle", "no se cumplen las condiciones")]
    if lg and sh:
        return out + [("skip", "se cumplen a la vez las de comprar y las de apostar a la baja")]
    side = "CALL" if lg else "PUT"
    fi = rules.get("filters") or {}
    if fi.get("skip_fomc") or fi.get("skip_dates"):
        from .market import fomc_days
        if fi.get("skip_fomc") and ctx.day in fomc_days():
            return out + [("skip", "hoy hay reunión de la Fed")]
        if ctx.day.isoformat() in fi.get("skip_dates", []):
            return out + [("skip", "fecha marcada para no operar")]
    if fi.get("skip_earnings") or fi.get("skip_cpi") or fi.get("skip_nfp"):
        from . import events
        if fi.get("skip_earnings") and events.is_event("earnings", ctx.day, rules["und"]):
            return out + [("skip", "hoy reacciona a sus resultados")]
        if fi.get("skip_cpi") and events.is_event("cpi", ctx.day):
            return out + [("skip", "hoy se publica el IPC")]
        if fi.get("skip_nfp") and events.is_event("nfp", ctx.day):
            return out + [("skip", "hoy se publica el informe de empleo")]
    lim = rules["limits"]
    if lim["max_trades_day"] and state["trades"] >= lim["max_trades_day"]:
        return out + [("skip", f"ya hizo {state['trades']} operaciones hoy (máximo {lim['max_trades_day']})")]
    if state["stopped"] and not lim["reenter_after_stop"]:
        return out + [("skip", "hoy ya saltó un stop")]
    if lim["cooldown_min"] and state.get("last_exit_min") is not None and t - state["last_exit_min"] < lim["cooldown_min"]:
        return out + [("skip", f"pausa de {lim['cooldown_min']} min tras cerrar")]
    return out + [("open", side)]


class Protect:
    """Adaptador para reutilizar noise_rules.tick_exit / qty_for con las protecciones de un bot creado."""

    def __init__(self, rules: dict):
        p, li = rules["protect"], rules["limits"]
        self.stop_loss, self.take_profit, self.trailing = p["stop_loss"], p["take_profit"], p["trailing"]
        self.max_hold_min, self.close_before_min = p["max_hold_min"], p["close_before_min"]
        self.overnight, self.max_days = bool(p.get("overnight")), p.get("max_days", 1)
        self.size_pct, self.leverage = li["size_pct"], rules["leverage"]
        self.vol_target = li["vol_target"] if li.get("size_mode") == "vol" else 0.0
        self.vol_days = li.get("vol_days", 20)
        self.lookback, self.trend_ma = needed_history(rules), 0
        ev = rules["eval"]
        self.checks = ev["times"] if ev["mode"] == "times" else []
        self.allow_long = rules["long"]["enabled"] and bool(rules["long"]["conds"])
        self.allow_short = rules["short"]["enabled"] and bool(rules["short"]["conds"])

    def without_stop(self):
        """Las mismas protecciones sin el stop de pérdida (lo gestiona exit_check, con ATR y precio de compra)."""
        import types
        return types.SimpleNamespace(stop_loss=0.0, take_profit=self.take_profit, trailing=self.trailing,
                                     max_hold_min=self.max_hold_min, close_before_min=self.close_before_min)


# ============================================================================= salidas finas (simulación y vivo)

def entry_stop_pct(rules: dict, dctx) -> float:
    """Stop de la operación al abrir: el % fijo, o N × ATR diario del índice × apalancamiento (si hay datos)."""
    p = rules["protect"]
    if p.get("stop_mode") == "atr" and dctx is not None:
        atr = dctx.value({"kind": "d_atr", "n": 14})
        if atr:
            return round(min(0.5, max(0.002, p["stop_atr_mult"] * atr / 100 * rules["leverage"])), 4)
    return p["stop_loss"]


def exit_check(prot, rules: dict, pos: dict, bid: float, held_min: float, mins_to_close: float) -> str | None:
    """Salidas vigiladas en cada precio. Devuelve el motivo, "PARTIAL" (vender una parte) o None. Mueve el stop a
    precio de compra (pos["be"]) cuando toca."""
    p = rules["protect"]
    if p.get("breakeven_at") and not pos.get("be") and bid >= pos["buy"] * (1 + p["breakeven_at"]):
        pos["be"] = True
    sp = pos.get("stop_pct", p["stop_loss"])
    stop_px = pos["buy"] * (1 - sp) if sp else None
    if pos.get("be"):
        stop_px = max(stop_px or 0.0, pos["buy"])
    if stop_px and bid <= stop_px:
        return "Breakeven stop" if pos.get("be") and stop_px >= pos["buy"] else "Stop loss"
    if p.get("partial_tp") and not pos.get("partial_done") and bid >= pos["buy"] * (1 + p["partial_tp"]):
        return "PARTIAL"
    return R.tick_exit(prot.without_stop(), pos["buy"], bid, pos["peak"], held_min, mins_to_close)


def may_carry(rules: dict, held_days: int) -> bool:
    """¿Se puede quedar la operación para mañana? held_days = sesiones desde la compra (0 el mismo día)."""
    p = rules["protect"]
    return bool(p.get("overnight")) and held_days < p.get("max_days", 1)


def tp_price(rules: dict, buy: float) -> float | None:
    """Precio de la orden límite de venta, si el bot la usa."""
    p = rules["protect"]
    return round(buy * (1 + p["take_profit"]), 2) if p.get("tp_limit") and p["take_profit"] else None


def partial_qty(qty: float, frac: float, price: float) -> float:
    """Acciones a vender en la venta parcial (0 si una de las dos partes quedaría por debajo de 1 $)."""
    import math

    from . import config
    part = math.floor(qty * frac * 10 ** config.SHARES_FRACTION) / 10 ** config.SHARES_FRACTION
    rest = round(qty - part, config.SHARES_FRACTION)
    return part if part * price >= config.SHARES_MIN_ORDER and rest * price >= config.SHARES_MIN_ORDER else 0.0


def pullback_hit(rules: dict, ctx, k: int, side: str, px: float) -> bool | None:
    """Entrada con retroceso: ¿ha vuelto el precio al nivel? None si el nivel no existe todavía."""
    lvl = _value(ctx, rules["entry"]["level"], k, None)
    if lvl is None:
        return None
    return px <= lvl if side == "CALL" else px >= lvl


# ============================================================================= simulación

def day_arrays(q) -> tuple[list, list, list, list]:
    """noise.Day -> listas por minuto rellenando los huecos con el último precio (volumen 0)."""
    c, h, l, v, last = [], [], [], [], None
    for i in range(q.n):
        x = q.c[i]
        if x is None:
            x = last if last is not None else (q.open or 0.0)
            c.append(x), h.append(x), l.append(x), v.append(0.0)
        else:
            c.append(x), h.append(q.h[i] if q.h[i] is not None else x), l.append(q.l[i] if q.l[i] is not None else x)
            v.append(q.v[i] or 0.0)
        last = x
    return c, h, l, v


def daily_data(rules: dict, loader=None, pre=None) -> dict:
    """Velas diarias que necesitan las reglas: {"und": DailySeries, "mkt": {sym: DailySeries}, "pre": PreMarket}
    (vacío si no hacen falta). `loader(sym)` -> {fecha: (o, h, l, c, v)}; por defecto market.daily (caché en disco).
    `pre`: PreMarket a usar (pruebas); por defecto la pre-apertura del índice desde Alpaca."""
    from . import market
    from .noise import premarket
    loader = loader or market.daily
    own, mkt, need_pre = daily_needs(rules)
    out = {"und": None, "mkt": {}, "pre": None}
    if own:
        out["und"] = market.DailySeries(loader(rules["und"]))
    for sym in mkt:
        out["mkt"][sym] = market.DailySeries(loader(sym))
    if need_pre:
        out["pre"] = pre or premarket(rules["und"])
    return out


def simulate(und: dict, etf: dict, rules: dict, start: date, end: date, capital: float = 100.0,
             compound: bool = True, costs=None, daily: dict | None = None, trace: dict | None = None) -> dict:
    """Repite días pasados minuto a minuto con estas reglas (como el bot en vivo, con el cierre de cada minuto).
    `trace` (dict, para ver un día): guarda el contexto del día y cada decisión con su motivo.
    `costs` = costs.Costs (por defecto "simple"); `daily` = daily_data(rules) si las reglas miran días anteriores."""
    from .costs import Costs
    from .market import vol_fraction

    costs = costs or Costs("simple")
    daily = daily or {}
    bull, bear = UNDERLYINGS[rules["und"]]["pairs"][rules["leverage"]]
    prot = Protect(rules)
    nh = needed_history(rules)
    tf = rules.get("timeframe", 1)
    dates = sorted(und)
    trades, equity, days_out, realized = [], [], [], 0.0
    carried, mtm = None, 0.0  # operación que se queda para el día siguiente y lo que llevaba ganado al cierre
    last_idx = max((i for i, d in enumerate(dates) if start <= d <= end), default=-1)
    for idx, d in enumerate(dates):
        if not (start <= d <= end) or idx < nh + 1:
            continue
        q, prev = und[d], und[dates[idx - 1]]
        op, pc = q.open, prev.last
        if not op or not pc:
            continue
        cap = capital + realized if compound else capital
        frac = vol_fraction(prot.size_pct, prot.vol_target, prot.leverage,
                            [und[x].last for x in dates[max(0, idx - prot.vol_days - 1): idx]], prot.vol_days)
        c, h, l, v = day_arrays(q)
        warm = day_arrays(prev)[0][-400:]
        dctx = DailyCtx(d, daily.get("und"), pc, daily.get("mkt"), daily.get("pre")) if daily else None
        ctx = DayCtx(d, c, h, l, v, warm, op, pc, [und[x] for x in dates[max(0, idx - 60): idx]], tf=tf, dctx=dctx)
        if trace is not None:
            trace.update(ctx=ctx, day=d, checks=[])
        n = q.n
        checks = set(eval_minutes(rules, n))
        pos, carried = carried, None
        was = mtm if pos else 0.0  # lo que ya estaba contado de la operación que viene de ayer
        pend = None  # entrada con retroceso pendiente: {"side", "until"}, o con orden límite: {..., "limit", "sym"}
        state = {"trades": 0, "stopped": False, "last_exit_min": None}
        day_pnl = 0.0
        mode = (rules.get("entry") or {}).get("mode")

        def eday(sym):
            return etf[sym].get(d) if sym else None

        def keep():
            return bool(pos) and may_carry(rules, idx - pos["idx"])

        def held_min(k):
            return pos["base"] + k + 1 if pos["idx"] != idx else k - pos["k"]

        def do_open(side, k, price=None):
            nonlocal pos
            sym = bull if side == "CALL" else bear
            e = eday(sym)
            buy = price or (costs.buy(sym, e, k, n) if e else None)
            if not buy:
                return
            qty = costs.take(sym, e, k - (costs.delay if price else 0), n, R.qty_for(cap, prot, buy, frac))
            if qty:
                pos = {"day": d.isoformat(), "side": side, "etf": sym, "k": k, "buy": buy, "qty": qty, "idx": idx, "base": 0,
                       "peak": buy - 2 * costs.half(sym, buy, k, n), "und": c[k], "stop_pct": entry_stop_pct(rules, dctx),
                       "be": False, "partial_done": False}
                state["trades"] += 1

        def do_limit(side, k):
            """Orden límite de compra por debajo del precio: se queda puesta unos minutos."""
            nonlocal pend
            sym = bull if side == "CALL" else bear
            e = eday(sym)
            ref = costs.buy(sym, e, k, n) if e else None
            if ref:
                pend = {"side": side, "until": k + rules["entry"]["max_wait"], "limit": round(ref * (1 - rules["entry"]["limit_pct"]), 2), "sym": sym}

        def limit_fill(k):
            """Precio al que entra en el minuto k, o None. Tiene que llegar hasta ahí el que vende (mínimo + media horquilla)."""
            e = eday(pend["sym"])
            lo = e.l[k] if e and k < len(e.l) else None
            if lo is None or lo + costs.half(pend["sym"], lo, k, n) > pend["limit"]:
                return None
            o = e.o[k]
            return min(pend["limit"], round(o + costs.half(pend["sym"], o, k, n), 2)) if o else pend["limit"]

        def tp_fill(k):
            """Precio de la orden límite de venta si en el minuto k alguien compró a ese precio, o None."""
            tp, e = tp_price(rules, pos["buy"]), eday(pos["etf"])
            if not tp or not e or (pos["idx"] == idx and k <= pos["k"]) or e.h[k] is None:
                return None
            if e.h[k] - costs.half(pos["etf"], e.h[k], k, n) < tp:
                return None
            o = e.o[k]
            return max(tp, round(o - costs.half(pos["etf"], o, k, n), 2)) if o else tp

        def partial(k, bid):
            nonlocal day_pnl, was
            part = partial_qty(pos["qty"], rules["protect"]["partial_frac"], bid)
            pos["partial_done"] = True
            if rules["protect"].get("be_after_partial"):
                pos["be"] = True
            if not part:
                return
            sell = round(bid, 2)
            pnl = part * (sell - pos["buy"])
            done = was * part / pos["qty"]
            day_pnl += pnl - done
            was -= done
            trades.append({**pos, "day": d.isoformat(), "buy_day": pos["day"], "qty": part, "sell": sell, "exit_k": k, "pnl": pnl, "pct": sell / pos["buy"] - 1,
                           "reason": "Partial take profit"})
            pos["qty"] = round(pos["qty"] - part, 4)

        def close(k, reason, bid=None):
            nonlocal pos, day_pnl, was
            e = eday(pos["etf"])
            sell = costs.give(pos["etf"], e, k, n, pos["qty"], bid) if e else None
            if sell is None:
                return
            pnl = pos["qty"] * (sell - pos["buy"])
            day_pnl += pnl - was
            was = 0.0
            trades.append({**pos, "day": d.isoformat(), "buy_day": pos["day"], "sell": sell, "exit_k": k, "pnl": pnl, "pct": sell / pos["buy"] - 1, "reason": reason})
            state["stopped"] = state["stopped"] or reason == "Stop loss"
            state["last_exit_min"] = k + 1
            pos = None

        if pos:  # viene de otro día: en cuanto abre, al precio de apertura, ya puede saltar el stop
            e = eday(pos["etf"])
            o = e.open if e else None
            if o:
                bid = costs.bid(pos["etf"], o, 0, n)
                pos["mae"] = min(pos.get("mae", 0.0), bid / pos["buy"] - 1)
                pos["mfe"] = max(pos.get("mfe", 0.0), bid / pos["buy"] - 1)
                r = exit_check(prot, rules, pos, bid, pos["base"], 9999)
                if r and r != "PARTIAL":
                    close(0, r, bid)
        for k in range(n):
            if pos:
                e = eday(pos["etf"])
                px = e.close_at(k) if e else None
                if px:
                    bid = costs.bid(pos["etf"], px, k, n)
                    pos["peak"] = max(pos["peak"], bid)
                    pos["mae"] = min(pos.get("mae", 0.0), bid / pos["buy"] - 1)
                    pos["mfe"] = max(pos.get("mfe", 0.0), bid / pos["buy"] - 1)
                    r = exit_check(prot, rules, pos, bid, held_min(k), 9999 if keep() else n - (k + 1))
                    tp = tp_fill(k) if r in (None, "PARTIAL", "Take profit") else None
                    if tp:
                        close(k, "Take profit", tp)
                    elif r == "PARTIAL":
                        partial(k, bid)
                    elif r:
                        close(k, r, bid)
            if pend and not pos:  # entrada con retroceso: ¿ha vuelto el precio al nivel?
                if k > pend["until"] or n - (k + 1) <= prot.close_before_min:
                    if trace is not None:
                        trace["checks"].append({"k": k, "price": c[k], "acts": [("expired", pend["side"])]})
                    pend = None
                elif "limit" in pend:
                    fp = limit_fill(k)
                    if fp:
                        if trace is not None:
                            trace["checks"].append({"k": k, "price": c[k], "acts": [("filled_limit", pend["side"])]})
                        do_open(pend["side"], k, fp)
                        pend = None
                elif pullback_hit(rules, ctx, k, pend["side"], c[k]):
                    if trace is not None:
                        trace["checks"].append({"k": k, "price": c[k], "acts": [("filled", pend["side"])]})
                    do_open(pend["side"], k)
                    pend = None
            if (k + 1) not in checks or n - (k + 1) <= prot.close_before_min:
                continue
            pinfo = None
            if pos:
                e = eday(pos["etf"])
                px = e.close_at(k) if e else None
                pinfo = {"side": pos["side"], "gain_pct": (costs.bid(pos["etf"], px, k, n) / pos["buy"] - 1) if px else 0.0,
                         "minutes": held_min(k)}
            acts = decide(rules, ctx, k, pinfo, state)
            if trace is not None:
                trace["checks"].append({"k": k, "price": c[k], "acts": acts})
            for act, arg in acts:
                if act == "close" and pos:
                    close(k, arg)
                elif act == "open" and not pos:
                    if mode == "limit":
                        if not pend:
                            do_limit(arg, k)
                    elif mode == "pullback":
                        if not pend:
                            pend = {"side": arg, "until": k + rules["entry"]["max_wait"]}
                    else:
                        do_open(arg, k)
        if pos and keep() and idx < last_idx:  # se queda para mañana: hoy cuenta lo que ha subido o bajado
            e = eday(pos["etf"])
            px = e.last if e else None
            mtm = (costs.bid(pos["etf"], px, n - 1, n) - pos["buy"]) * pos["qty"] if px else was
            day_pnl += mtm - was
            pos["base"] = pos["base"] + n if pos["idx"] != idx else n - 1 - pos["k"]
            carried = pos
        elif pos:
            close(n - 1, "End of day")
            if pos:  # sin datos del ETF ese día: se mantiene hasta que los haya
                carried, mtm = pos, was
        days_out.append({"day": d.isoformat(), "pnl": day_pnl})
        if day_pnl:
            realized += day_pnl
            equity.append({"day": d.isoformat(), "capital": round(capital + realized, 2), "pnl": round(day_pnl, 2)})
    return {"trades": trades, "equity": equity, "daily": days_out, "realized": realized}


def split_check(trades: list, daily: list, end: date) -> dict:
    """Años antiguos frente a los 2 últimos (capital fijo). Pasa si gana en los dos con factor de beneficio > 1."""
    split = date(end.year - 2, end.month, min(end.day, 28)).isoformat()
    out = {}
    for name, sel in (("old", lambda x: x < split), ("recent", lambda x: x >= split)):
        dd = [x["day"] for x in daily if sel(x["day"])]
        pnls = [t["pnl"] for t in trades if sel(t["day"])]
        gp, gl = sum(p for p in pnls if p > 0), -sum(p for p in pnls if p < 0)
        out[name] = {"from": dd[0] if dd else split, "to": dd[-1] if dd else split, "n": len(pnls),
                     "pnl": round(sum(pnls), 2), "pf": round(gp / gl, 2) if gl else (99.0 if gp else None)}
    o, r = out["old"], out["recent"]
    if o["n"] < 20 or r["n"] < 10:
        verdict, why = "pocos datos", "Hace muy pocas operaciones para juzgarla (menos de 20 en los años antiguos o de 10 en los 2 últimos)."
    elif o["pnl"] > 0 and r["pnl"] > 0 and (o["pf"] or 0) > 1 and (r["pf"] or 0) > 1:
        verdict, why = "pasa", "Gana tanto en los años antiguos como en los 2 últimos."
    elif o["pnl"] > 0 >= r["pnl"]:
        verdict, why = "no pasa", "Ganaba antes pero pierde en los 2 últimos años: puede que ya no funcione o que fuera suerte."
    elif r["pnl"] > 0 >= o["pnl"]:
        verdict, why = "no pasa", "Gana en los 2 últimos años pero perdía antes: puede ser suerte reciente."
    else:
        verdict, why = "no pasa", "Pierde en los dos tramos."
    return {**out, "verdict": verdict, "why": why}


def validation(und: dict, etf: dict, rules: dict, capital: float = 100.0, costs=None, daily: dict | None = None) -> dict:
    """¿Las reglas aguantan fuera del periodo en el que se diseñaron? Una simulación de toda la historia con capital
    fijo, medida por separado en los años antiguos y los 2 últimos, y en tramos de 6 meses."""
    from .metrics import window_verdict, windows
    dates = sorted(und)
    res = simulate(und, etf, rules, dates[0], dates[-1], capital=capital, compound=False, costs=costs, daily=daily)
    out = split_check(res["trades"], res["daily"], dates[-1])
    w = windows(res["daily"], res["trades"])
    wv, wwhy = window_verdict(w)
    return {**out, "windows": {**w, "verdict": wv, "why": wwhy}}


# ============================================================================= sensibilidad

def param_space(rules: dict) -> list[dict]:
    """Los números de las reglas que se pueden retocar: {label, base, set(reglas, valor), is_int, lo, hi}."""
    out = []

    def add(label, path_get, path_set, is_int, lo, hi):
        base = path_get()
        if base:
            out.append({"label": label, "base": base, "set": path_set, "is_int": is_int, "lo": lo, "hi": hi})

    def at(r, path):  # el operando de las reglas `r` en esa ruta (grupo, índices, lado, a/b)
        x = r
        for k in path:
            x = x[k]
        return x

    for g in ("long", "short", "exit_long", "exit_short"):
        for ci, c0 in enumerate(rules[g]["conds"]):
            simple = ([((g, "conds", ci), c0)] if "group" not in c0 else
                      [((g, "conds", ci, "group", "conds", si), x) for si, x in enumerate(c0["group"]["conds"])])
            for cpath, c in simple:
                for side in ("left", "right"):
                    o = c[side]
                    targets = [(cpath + (side,), o)]
                    if o["kind"] == "expr":
                        targets = [(cpath + (side, "a"), o["a"]), (cpath + (side, "b"), o["b"])]
                        add(f"multiplicador de {operand_text(o)}", lambda o=o: o["m"],
                            lambda r, v, pth=cpath + (side,): at(r, pth).__setitem__("m", v), False, -1000, 1000)
                    for opath, oo in targets:
                        for p in OPERANDS[oo["kind"]].get("params", []):
                            if p.get("type") == "choice":
                                continue
                            add(f"{operand_text(oo)} · {p['label']}", lambda oo=oo, p=p: oo[p["name"]],
                                lambda r, v, pth=opath, p=p: at(r, pth).__setitem__(p["name"], v),
                                isinstance(p["default"], int), p["min"], p["max"])
                    if o["kind"] == "number" and c["left"]["kind"] not in ("time", "weekday") and side == "right" and o["value"]:
                        add(f"valor de «{cond_text(c)}»", lambda o=o: o["value"],
                            lambda r, v, pth=cpath + ("right",): at(r, pth).__setitem__("value", v), False, -1e9, 1e9)
    if rules.get("source") == "python":  # los números del plugin (PARAMS)
        from . import plugins
        spec = plugins.info((rules.get("plugin") or {}).get("name", "")).get("params") or {}
        for k, v0 in (rules.get("plugin") or {}).get("params", {}).items():
            add(f"plugin · {k}", lambda k=k: rules["plugin"]["params"][k],
                lambda r, v, k=k: r["plugin"]["params"].__setitem__(k, v), isinstance(spec.get(k), int), -1e9, 1e9)
    for key, label in (("stop_loss", "stop de pérdida"), ("take_profit", "take profit"), ("trailing", "trailing"),
                       ("stop_atr_mult", "stop × ATR"), ("breakeven_at", "stop a precio de compra"),
                       ("partial_tp", "venta parcial")):
        if key == "stop_atr_mult" and rules["protect"].get("stop_mode") != "atr":
            continue
        add(label, lambda key=key: rules["protect"].get(key, 0),
            lambda r, v, key=key: r["protect"].__setitem__(key, v), False, 0, 10.0 if key == "stop_atr_mult" else 2.0)
    return out


def with_values(rules: dict, params: list[dict], values) -> dict:
    r = copy.deepcopy(rules)
    for p, v in zip(params, values):
        p["set"](r, v)
    return validate(r)


def variants(rules: dict, max_params: int = 6) -> list[tuple[str, str, dict]]:
    """Versiones de las reglas con cada número importante un 25 % más bajo y más alto: (parámetro, cambio, reglas).
    Si el resultado cambia mucho con estos retoques, la estrategia es frágil (ajustada a la suerte del pasado)."""
    out = []
    for p in param_space(rules)[:max_params]:
        for f, tag in ((0.75, "−25 %"), (1.25, "+25 %")):
            v = p["base"] * f
            v = int(round(v)) if p["is_int"] else round(v, 4)
            if p["is_int"] and v == p["base"]:
                v = p["base"] - 1 if f < 1 else p["base"] + 1
            v = min(p["hi"], max(p["lo"], v))
            if v != p["base"]:
                out.append((p["label"], tag, with_values(rules, [p], [v])))
    return out
