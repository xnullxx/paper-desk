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
    "QQQ": {"label": "Nasdaq-100 (QQQ)", "pairs": {3: ("TQQQ", "SQQQ"), 2: ("QLD", "QID"), 1: ("QQQ", "PSQ")}},
    "SPY": {"label": "S&P 500 (SPY)", "pairs": {3: ("SPXL", "SPXS"), 2: ("SSO", "SDS"), 1: ("SPY", "SH")}},
    "SOXX": {"label": "Semiconductores (SOXX)", "pairs": {3: ("SOXL", "SOXS")}},
    "IWM": {"label": "Small caps (IWM)", "pairs": {3: ("TNA", "TZA"), 2: ("UWM", "TWM"), 1: ("IWM", "RWM")}},
    "DIA": {"label": "Dow Jones (DIA)", "pairs": {3: ("UDOW", "SDOW"), 2: ("DDM", "DXD"), 1: ("DIA", "DOG")}},
}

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
}
OPS = {">": "es mayor que", "<": "es menor que", ">=": "es mayor o igual que", "<=": "es menor o igual que",
       "crosses_above": "cruza hacia arriba", "crosses_below": "cruza hacia abajo"}
GROUPS = {"long": "Comprar (apostar a que sube) cuando", "short": "Apostar a la baja cuando",
          "exit_long": "Cerrar la compra cuando", "exit_short": "Cerrar la apuesta a la baja cuando"}
POSITION_ONLY = {"pos_gain", "pos_minutes"}


def default_rules() -> dict:
    return {
        "und": "QQQ", "leverage": 3,
        "eval": {"mode": "every", "every_min": 5, "times": ["10:00", "11:00", "12:00", "13:00", "14:00", "15:00"]},
        "entry_start": "09:45", "entry_end": "15:30",
        "long": {"enabled": True, "logic": "all", "conds": []},
        "short": {"enabled": True, "logic": "all", "conds": []},
        "exit_long": {"enabled": True, "logic": "any", "conds": []},
        "exit_short": {"enabled": True, "logic": "any", "conds": []},
        "protect": {"stop_loss": 0.05, "take_profit": 0.0, "trailing": 0.0, "max_hold_min": 0, "close_before_min": 5},
        "limits": {"max_trades_day": 0, "reenter_after_stop": True, "cooldown_min": 0, "size_pct": 1.0},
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


def _clean_operand(o) -> dict:
    if not isinstance(o, dict) or o.get("kind") not in OPERANDS:
        return {"kind": "price"}
    spec = OPERANDS[o["kind"]]
    out = {"kind": o["kind"]}
    for p in spec.get("params", []):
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
    return out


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
    ev = d.get("eval") or {}
    r["eval"]["mode"] = "times" if ev.get("mode") == "times" else "every"
    try:
        r["eval"]["every_min"] = int(ev.get("every_min", 5))
    except (TypeError, ValueError):
        r["eval"]["every_min"] = 5
    if r["eval"]["every_min"] not in (1, 2, 5, 10, 15, 30, 60):
        r["eval"]["every_min"] = 5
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
        conds = []
        for c in (src.get("conds") or [])[:12]:
            if isinstance(c, dict):
                conds.append({"left": _clean_operand(c.get("left")), "op": c.get("op") if c.get("op") in OPS else ">",
                              "right": _clean_operand(c.get("right"))})
        r[g]["conds"] = conds
    p, bp = d.get("protect") or {}, base["protect"]
    rng = {"stop_loss": (0, 0.5), "take_profit": (0, 2.0), "trailing": (0, 0.5), "max_hold_min": (0, 390),
           "close_before_min": (1, 30)}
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
    return r


def needed_history(rules: dict) -> int:
    """Días de historia que necesitan los indicadores (zona de ruido, volumen relativo)."""
    n = 1
    for g in GROUPS:
        for c in rules[g]["conds"]:
            for o in (c["left"], c["right"]):
                if o["kind"] in ("zone_high", "zone_low"):
                    n = max(n, o["days"])
                if o["kind"] == "relvol":
                    n = max(n, 20)
    return n


def eval_minutes(rules: dict, session_min: int = 390) -> list[int]:
    """Minutos desde las 9:30 (cierre de la vela) en los que se comprueban las reglas."""
    ev = rules["eval"]
    if ev["mode"] == "times":
        return sorted({R.minute_of(t) for t in ev["times"] if 0 < R.minute_of(t) < session_min})
    step = ev["every_min"]
    return list(range(step, session_min, step))


# ============================================================================= textos

def operand_text(o: dict) -> str:
    k = o["kind"]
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
    return OPERANDS[k]["label"].lower()


def cond_text(c: dict) -> str:
    right = c["right"]
    if c["left"]["kind"] == "time" and right["kind"] == "number":
        v = int(right["value"])
        rt = f"las {v // 60}:{v % 60:02d}"
    elif c["left"]["kind"] in ("chg_open", "chg_n", "gap", "pos_gain") and right["kind"] == "number":
        rt = f"{right['value']:g} %"
    else:
        rt = operand_text(right)
    return f"{operand_text(c['left'])} {OPS[c['op']]} {rt}"


def describe(rules: dict) -> str:
    bull, bear = UNDERLYINGS[rules["und"]]["pairs"][rules["leverage"]]
    ev = rules["eval"]
    when = f"a las {', '.join(ev['times'])}" if ev["mode"] == "times" else f"cada {ev['every_min']} min"
    parts = [f"Mira {rules['und']} {when} (entradas de {rules['entry_start']} a {rules['entry_end']})."]
    for g, etf in (("long", bull), ("short", bear)):
        grp = rules[g]
        if grp["enabled"] and grp["conds"]:
            j = " Y " if grp["logic"] == "all" else " O "
            parts.append(f"{'Compra' if g == 'long' else 'Apuesta a la baja con'} {etf} si {j.join(cond_text(c) for c in grp['conds'])}.")
    for g in ("exit_long", "exit_short"):
        grp = rules[g]
        if grp["enabled"] and grp["conds"]:
            j = " Y " if grp["logic"] == "all" else " O "
            parts.append(f"{'Cierra la compra' if g == 'exit_long' else 'Cierra la apuesta a la baja'} si {j.join(cond_text(c) for c in grp['conds'])}.")
    p = rules["protect"]
    prot = [f"stop −{p['stop_loss'] * 100:g} %" if p["stop_loss"] else "", f"take profit +{p['take_profit'] * 100:g} %" if p["take_profit"] else "",
            f"trailing −{p['trailing'] * 100:g} %" if p["trailing"] else "", f"máx. {p['max_hold_min']} min" if p["max_hold_min"] else ""]
    parts.append("Protección: " + ", ".join(x for x in prot if x) + ("; " if any(prot) else "") + f"vende {p['close_before_min']} min antes del cierre.")
    return " ".join(parts)


def problems(rules: dict) -> list[str]:
    """Avisos de reglas que no tienen sentido (no impiden guardar)."""
    out = []
    if not any(rules[g]["enabled"] and rules[g]["conds"] for g in ("long", "short")):
        out.append("No hay ninguna regla para abrir operaciones: el bot nunca operará.")
    for g in ("long", "short"):
        for c in rules[g]["conds"]:
            if c["left"]["kind"] in POSITION_ONLY or c["right"]["kind"] in POSITION_ONLY:
                out.append(f"'{GROUPS[g]}' usa datos de la operación abierta: al abrir todavía no hay operación, así que nunca se cumplirá.")
    for g in GROUPS:
        for c in rules[g]["conds"]:
            lu, ru = OPERANDS[c["left"]["kind"]]["unit"], OPERANDS[c["right"]["kind"]]["unit"]
            if "number" not in (lu, ru) and lu != ru:
                out.append(f"'{cond_text(c)}' compara cosas de distinto tipo ({lu} con {ru}).")
    return out


# ============================================================================= indicadores del día (sin mirar el futuro)

class DayCtx:
    """Series minuto a minuto del índice para un día. c/h/l/v: listas por minuto desde las 9:30 (ya rellenadas);
    warm_c: cierres de 1 min anteriores (para medias y RSI); hist: días anteriores (noise.Day) para zona y volumen."""

    def __init__(self, day: date, c, h, l, v, warm_c, op: float, pc: float, hist: list):
        self.day, self.c, self.h, self.l, self.v = day, c, h, l, v
        self.warm_c, self.op, self.pc, self.hist = warm_c or [], op, pc, hist or []
        self.m = len(c)
        self._cache: dict = {}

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
        full = list(self.warm_c) + list(c)
        w = len(self.warm_c)
        if k == "ema":
            n, a, e, out = o["n"], 2 / (o["n"] + 1), None, []
            for x in full:
                e = x if e is None else e + a * (x - e)
                out.append(e)
            return out[w:] if len(full) >= n else [None] * m
        if k == "sma":
            n, out, s = o["n"], [], 0.0
            for i, x in enumerate(full):
                s += x
                if i >= n:
                    s -= full[i - n]
                out.append(s / n if i >= n - 1 else None)
            return out[w:]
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
            return out[w:]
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
    return s[i] if 0 <= i < len(s) else None


def cond_true(ctx: DayCtx, c: dict, i: int, pos: dict | None = None) -> bool:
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
    if pos:
        g = rules["exit_long"] if pos["side"] == "CALL" else rules["exit_short"]
        if group_true(ctx, g, i, pos):
            out.append(("close", "Rule exit"))
            pos = None
        else:
            return [("hold", "")]
    t = i + 1
    if not (R.minute_of(rules["entry_start"]) <= t <= R.minute_of(rules["entry_end"])):
        return out + [("idle", "fuera del horario de entradas")]
    lg, sh = group_true(ctx, rules["long"], i), group_true(ctx, rules["short"], i)
    if not (lg or sh):
        return out + [("idle", "no se cumplen las condiciones")]
    if lg and sh:
        return out + [("skip", "se cumplen a la vez las de comprar y las de apostar a la baja")]
    side = "CALL" if lg else "PUT"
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
        self.size_pct, self.leverage = li["size_pct"], rules["leverage"]
        self.lookback, self.trend_ma = needed_history(rules), 0
        ev = rules["eval"]
        self.checks = ev["times"] if ev["mode"] == "times" else []
        self.allow_long = rules["long"]["enabled"] and bool(rules["long"]["conds"])
        self.allow_short = rules["short"]["enabled"] and bool(rules["short"]["conds"])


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


def simulate(und: dict, etf: dict, rules: dict, start: date, end: date, capital: float = 100.0,
             compound: bool = True, half: float = 0.01) -> dict:
    """Repite días pasados minuto a minuto con estas reglas (como el bot en vivo, con el cierre de cada minuto)."""
    bull, bear = UNDERLYINGS[rules["und"]]["pairs"][rules["leverage"]]
    prot = Protect(rules)
    nh = needed_history(rules)
    dates = sorted(und)
    trades, equity, realized = [], [], 0.0
    for idx, d in enumerate(dates):
        if not (start <= d <= end) or idx < nh + 1:
            continue
        q, prev = und[d], und[dates[idx - 1]]
        op, pc = q.open, prev.last
        if not op or not pc:
            continue
        cap = capital + realized if compound else capital
        c, h, l, v = day_arrays(q)
        warm = day_arrays(prev)[0][-400:]
        ctx = DayCtx(d, c, h, l, v, warm, op, pc, [und[x] for x in dates[max(0, idx - 60): idx]])
        n = q.n
        checks = set(eval_minutes(rules, n))
        pos = None
        state = {"trades": 0, "stopped": False, "last_exit_min": None}
        day_pnl = 0.0

        def px_etf(sym, k):
            e = etf[sym].get(d)
            return e.close_at(k) if e else None

        def close(k, reason):
            nonlocal pos, day_pnl
            px = px_etf(pos["etf"], k)
            if px is None:
                return
            sell = round(px - half, 2)
            pnl = pos["qty"] * (sell - pos["buy"])
            day_pnl += pnl
            trades.append({**pos, "sell": sell, "exit_k": k, "pnl": pnl, "pct": sell / pos["buy"] - 1, "reason": reason})
            state["stopped"] = state["stopped"] or reason == "Stop loss"
            state["last_exit_min"] = k + 1
            pos = None

        for k in range(n):
            if pos:
                px = px_etf(pos["etf"], k)
                if px:
                    bid = px - half
                    pos["peak"] = max(pos["peak"], bid)
                    r = R.tick_exit(prot, pos["buy"], bid, pos["peak"], k - pos["k"], n - (k + 1))
                    if r:
                        close(k, r)
            if (k + 1) not in checks or n - (k + 1) <= prot.close_before_min:
                continue
            pinfo = None
            if pos:
                e = px_etf(pos["etf"], k)
                pinfo = {"side": pos["side"], "gain_pct": ((e - half) / pos["buy"] - 1) if e else 0.0, "minutes": k - pos["k"]}
            for act, arg in decide(rules, ctx, k, pinfo, state):
                if act == "close" and pos:
                    close(k, arg)
                elif act == "open":
                    sym = bull if arg == "CALL" else bear
                    e = px_etf(sym, k)
                    if not e:
                        continue
                    buy = round(e + half, 2)
                    qty = R.qty_for(cap, prot, buy)
                    if qty:
                        pos = {"day": d.isoformat(), "side": arg, "etf": sym, "k": k, "buy": buy, "qty": qty,
                               "peak": buy - 2 * half, "und": c[k]}
                        state["trades"] += 1
        if pos:
            close(n - 1, "End of day")
        if day_pnl:
            realized += day_pnl
            equity.append({"day": d.isoformat(), "capital": round(capital + realized, 2), "pnl": round(day_pnl, 2)})
    return {"trades": trades, "equity": equity, "realized": realized}


def validation(und: dict, etf: dict, rules: dict, capital: float = 100.0) -> dict:
    """¿Las reglas aguantan fuera del periodo en el que se diseñaron? Se miden por separado los años antiguos y los
    2 últimos años (capital fijo para comparar). Pasa si ganan en los dos tramos con factor de beneficio > 1."""
    dates = sorted(und)
    end = dates[-1]
    split = date(end.year - 2, end.month, min(end.day, 28))
    out = {}
    for name, (a, b) in (("old", (dates[0], split)), ("recent", (split, end))):
        res = simulate(und, etf, rules, a, b, capital=capital, compound=False)
        pnls = [t["pnl"] for t in res["trades"]]
        gp, gl = sum(p for p in pnls if p > 0), -sum(p for p in pnls if p < 0)
        out[name] = {"from": a.isoformat(), "to": b.isoformat(), "n": len(pnls), "pnl": round(res["realized"], 2),
                     "pf": round(gp / gl, 2) if gl else (99.0 if gp else None)}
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

