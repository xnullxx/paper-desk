"""De dónde salen los bots fijos y sus estrategias.

La plataforma (motor, panel, creador de bots, simulador) es pública; las estrategias de cada persona no. Al arrancar
se lee `privado/estrategias.json` (carpeta que nunca se sube al repositorio); si no existe, el ejemplo
`qqqbots/ejemplos/estrategias.json`, que usa la configuración neutra del estudio público.

Formato:
{
  "bots": {                                    # un bot de zona de ruido por entrada; la clave es su modo y su base
    "mi_bot": {"name": "Mi bot", "tab": "QQQ", "und": "QQQ", "color": "#38bdf8", "tag": "🔵 ",
               "config": {...}}                # NoiseConfig: lo que falte, valor neutro; es lo que restaura "Volver
  },                                           # a la configuración por defecto" del panel
  "templates": {                               # plantillas propias para el creador de bots (opcional)
    "mi_plantilla": {"label": "...", "help": "...", "rules": {...}}
  }
}
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from . import config

log = logging.getLogger("qqqbots")
EXAMPLE = Path(__file__).parent / "ejemplos" / "estrategias.json"


def source() -> Path:
    p = config.PRIVATE_DIR / "estrategias.json"
    return p if p.exists() else EXAMPLE


def is_private() -> bool:
    return source() != EXAMPLE


def _raw() -> dict:
    p = source()
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001  un archivo roto no debe impedir arrancar: se usa el ejemplo
        log.error("No pude leer %s (%s); uso el ejemplo", p, e)
        return json.loads(EXAMPLE.read_text(encoding="utf-8"))


def make_spec(mode: str, d: dict) -> dict:
    """Ficha de un bot: nombre, índice, par de ETFs por apalancamiento y su configuración por defecto."""
    from . import noise_rules as R
    from .custom_rules import UNDERLYINGS

    und = d.get("und") if d.get("und") in UNDERLYINGS else "QQQ"
    pairs = UNDERLYINGS[und]["pairs"]
    cfg = R.validate(d.get("config") or {}, pairs)
    bull, bear = pairs[cfg.leverage]
    return {"mode": mode, "name": str(d.get("name") or mode)[:40], "tab": str(d.get("tab") or und)[:12],
            "und": und, "bull": bull, "bear": bear,
            "color": d.get("color") or "#38bdf8", "tag": d.get("tag") or f"{d.get('name') or mode} · ",
            "pairs": pairs, "config": cfg.to_dict()}


def bot_specs() -> dict[str, dict]:
    bots = _raw().get("bots") or {}
    out = {}
    for mode, d in bots.items():
        if not isinstance(d, dict) or not mode.replace("_", "").isalnum() or mode.startswith("cb_") or mode == "system":
            log.error("Bot %r de %s ignorado (nombre de modo no válido)", mode, source().name)
            continue
        out[mode] = make_spec(mode, d)
    if not out:  # siempre al menos un bot
        out = {m: make_spec(m, d) for m, d in json.loads(EXAMPLE.read_text(encoding="utf-8"))["bots"].items()}
    return out


def private_templates() -> dict:
    t = _raw().get("templates") or {}
    return {k: v for k, v in t.items() if isinstance(v, dict) and isinstance(v.get("rules"), dict)}
