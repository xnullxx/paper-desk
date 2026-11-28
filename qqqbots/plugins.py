"""Estrategias en Python: para lo que no se puede expresar con las reglas del panel.

Un plugin es un archivo .py con una función `decide`. Se buscan en:
  - privado/python/*.py          los tuyos (no se suben nunca al repositorio)
  - qqqbots/ejemplos/python/*.py ejemplos públicos

Un bot creado en el panel lo usa eligiendo «Quién decide → código Python». El bot sigue teniendo su dinero, su horario
de comprobaciones, sus protecciones (stop, objetivo, venta antes del cierre), sus filtros de días y sus límites; el
plugin solo dice en cada comprobación si abrir, cerrar o nada. Se simula y se opera exactamente igual que unas reglas.

Contrato del archivo (ver qqqbots/ejemplos/python/cruce_medias.py):

    NAME = "Mi estrategia"                  # opcional: nombre en el panel
    DESCRIPTION = "Qué hace, en una frase"  # opcional
    PARAMS = {"rapida": 9, "lenta": 21}     # opcional: números que se cambian desde el panel (y se optimizan)
    USES = [{"kind": "d_sma", "n": 50}]     # opcional: datos de días anteriores u otros mercados que vas a pedir

    def decide(ctx, i, pos, p):
        # ctx.at("ema", i, n=9)  -> valor de un indicador en el minuto i (los mismos que en las reglas del panel)
        # ctx.c[i], ctx.h[i], ctx.l[i], ctx.v[i] -> cierre, máximo, mínimo y volumen de cada minuto desde las 9:30
        # ctx.op, ctx.pc -> apertura de hoy y cierre de ayer; ctx.day -> la fecha
        # pos -> None, o {"side": "CALL" (compra) / "PUT" (a la baja), "gain_pct": 0.012, "minutes": 35}
        # p -> los PARAMS (con los valores elegidos en el panel)
        return "long"   # comprar · "short" apostar a la baja · "close" cerrar · None nada
        # (también se puede devolver ("long", "motivo") para verlo en las decisiones)

Cuidado: un plugin es código que se ejecuta en tu ordenador con tus permisos. Usa solo archivos que hayas escrito tú
o que hayas leído y entiendas. El panel nunca descarga ni instala plugins.
"""
from __future__ import annotations

import importlib.util
import logging
import re
from pathlib import Path

from . import config

log = logging.getLogger("qqqbots")
NAME_RE = re.compile(r"[A-Za-z0-9_-]{1,60}")
EXAMPLES = Path(__file__).parent / "ejemplos" / "python"
_CACHE: dict = {}   # ruta -> (mtime, módulo o error)
_WARNED: set = set()


def dirs() -> list[Path]:
    return [EXAMPLES, config.PRIVATE_DIR / "python"]  # los privados mandan si se llaman igual


_FILES: dict = {"at": 0.0, "key": None, "files": {}}


def files() -> dict[str, Path]:
    """Los plugins que hay (se vuelve a mirar la carpeta como mucho cada 3 s: la simulación llama miles de veces)."""
    import time
    key = tuple(str(d) for d in dirs())
    if _FILES["key"] == key and time.monotonic() - _FILES["at"] < 3:
        return _FILES["files"]
    out = {}
    for d in dirs():
        if d.is_dir():
            for f in sorted(d.glob("*.py")):
                if NAME_RE.fullmatch(f.stem) and not f.stem.startswith("_"):
                    out[f.stem] = f
    _FILES.update(at=time.monotonic(), key=key, files=out)
    return out


def load(name: str):
    """El módulo del plugin, o una cadena con el error (se vuelve a cargar si cambias el archivo)."""
    import time
    f = files().get(name) if name and NAME_RE.fullmatch(name) else None
    if not f:
        return f"no existe el plugin «{name}» (ponlo en privado/python/{name}.py)"
    hit = _CACHE.get(str(f))
    if hit and time.monotonic() - hit[2] < 3:
        return hit[1]
    mt = f.stat().st_mtime
    if hit and hit[0] == mt:
        _CACHE[str(f)] = (mt, hit[1], time.monotonic())
        return hit[1]
    try:
        spec = importlib.util.spec_from_file_location(f"paperdesk_plugin_{name}", f)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        if not callable(getattr(mod, "decide", None)):
            raise ValueError("le falta la función decide(ctx, i, pos, p)")
        res = mod
    except Exception as e:  # noqa: BLE001
        res = f"el plugin «{name}» tiene un error: {type(e).__name__}: {str(e)[:160]}"
    _CACHE[str(f)] = (mt, res, time.monotonic())
    return res


def info(name: str) -> dict:
    m = load(name)
    if isinstance(m, str):
        return {"name": name, "error": m}
    params = {k: v for k, v in (getattr(m, "PARAMS", None) or {}).items()
              if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool)}
    uses = [u for u in (getattr(m, "USES", None) or []) if isinstance(u, dict) and "kind" in u]
    return {"name": name, "label": str(getattr(m, "NAME", name))[:60], "description": str(getattr(m, "DESCRIPTION", ""))[:300],
            "params": params, "uses": uses, "private": str(files()[name]).startswith(str(config.PRIVATE_DIR))}


def catalog() -> list[dict]:
    return [info(n) for n in files()]


def clean_params(name: str, given: dict | None) -> dict:
    """Solo los números que el plugin declara en PARAMS (si no se da uno, su valor por defecto)."""
    base = info(name).get("params") or {}
    out = {}
    for k, v in base.items():
        x = (given or {}).get(k, v)
        try:
            x = float(x)
        except (TypeError, ValueError):
            x = float(v)
        out[k] = int(round(x)) if isinstance(v, int) else x
    return out


def signal(rules: dict, ctx, i: int, pos: dict | None) -> tuple[str | None, str]:
    """(qué hacer, motivo) según el plugin del bot. Un plugin que falla no opera (y se avisa en el registro)."""
    pl = rules.get("plugin") or {}
    name = pl.get("name", "")
    m = load(name)
    if isinstance(m, str):
        return None, m
    try:
        r = m.decide(ctx, i, pos, dict(pl.get("params") or {}))
    except Exception as e:  # noqa: BLE001
        msg = f"error en el plugin «{name}»: {type(e).__name__}: {str(e)[:120]}"
        if (name, str(e)) not in _WARNED:
            _WARNED.add((name, str(e)))
            log.warning(msg)
        return None, msg
    why = ""
    if isinstance(r, (tuple, list)) and r:
        r, why = r[0], str(r[1] if len(r) > 1 else "")[:120]
    return (r if r in ("long", "short", "close") else None), why
