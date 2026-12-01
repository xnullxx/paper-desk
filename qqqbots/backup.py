"""Copias de seguridad de los datos: las bases de cada bot (operaciones, decisiones, ajustes), los bots creados, el
calendario de eventos y tus estrategias privadas. Se hacen solas cada día tras el cierre (se guardan las últimas 14) y
también desde el panel o con `qqq.cmd backup`.

Las bases se copian con la API de copias de SQLite: la copia es correcta aunque el programa esté escribiendo.
No se copian las claves (.env) ni las velas descargadas (se vuelven a descargar).

Restaurar: `qqq.cmd restore <carpeta>` con el programa parado, o desde el panel: se apunta la petición, el programa se
reinicia y la restaura al arrancar, antes de abrir nada. Antes guarda una copia del estado actual.
"""
from __future__ import annotations

import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from . import config

KEEP = 14
FILES = ("custom_bots.json", "events.json", "calendar.json", "sims.json", "gallery_checks.json", "spreads.json")
RESTART_CODE = 75  # el programa se cierra a propósito para volver a arrancar (restaurar una copia)


def root() -> Path:
    return config.DATA_DIR / "backups"


def backup_all(label: str | None = None, keep: int = KEEP) -> dict:
    stamp = datetime.now(config.ET).strftime("%Y-%m-%d_%H%M%S") + (f"_{label}" if label else "")
    dest = root() / stamp
    dest.mkdir(parents=True, exist_ok=True)
    dbs, other = [], []
    for f in sorted(config.DATA_DIR.glob("*.db")):
        src = sqlite3.connect(f"file:{f.as_posix()}?mode=ro", uri=True, timeout=30)
        dst = sqlite3.connect(dest / f.name)
        try:
            with dst:
                src.backup(dst)
        finally:
            src.close()
            dst.close()
        dbs.append(f.name)
    for name in FILES:
        f = config.DATA_DIR / name
        if f.exists():
            shutil.copy2(f, dest / name)
            other.append(name)
    priv = config.PRIVATE_DIR
    if priv.is_dir():  # tus estrategias e investigación (sin carpetas pesadas de datos)
        for f in priv.rglob("*"):
            if f.is_file() and f.suffix in (".json", ".py", ".md", ".txt", ".csv") and f.stat().st_size < 20_000_000:
                t = dest / "privado" / f.relative_to(priv)
                t.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, t)
                other.append(f"privado/{f.relative_to(priv).as_posix()}")
    pruned = prune(keep)
    size = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file())
    return {"folder": dest.name, "dbs": dbs, "files": other, "bytes": size, "pruned": pruned}


def prune(keep: int = KEEP) -> list[str]:
    """Borra las copias automáticas más antiguas (las que tienen etiqueta, como las de antes de restaurar, se quedan)."""
    auto = sorted(p for p in root().iterdir() if p.is_dir() and p.name.count("_") == 1) if root().exists() else []
    gone = []
    for p in auto[:-keep] if keep > 0 else []:
        shutil.rmtree(p, ignore_errors=True)
        gone.append(p.name)
    return gone


def list_backups() -> list[dict]:
    if not root().exists():
        return []
    out = []
    for p in sorted(root().iterdir(), reverse=True):
        if p.is_dir():
            out.append({"folder": p.name, "bytes": sum(f.stat().st_size for f in p.rglob("*") if f.is_file()),
                        "dbs": len(list(p.glob("*.db")))})
    return out


def folder_of(folder: str) -> Path:
    src = root() / folder
    if not (folder and src.is_dir() and src.parent == root()):
        raise ValueError(f"no existe la copia «{folder}»")
    return src


def check(folder: str) -> list[str]:
    """Comprueba que la copia existe y que todas sus bases están enteras. Devuelve sus nombres."""
    src = folder_of(folder)
    dbs = sorted(src.glob("*.db"))
    if not dbs:
        raise ValueError("la copia no tiene ninguna base de datos")
    for f in dbs:
        try:
            c = sqlite3.connect(f"file:{f.as_posix()}?mode=ro", uri=True, timeout=10)
            try:
                ok = c.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            finally:
                c.close()
        except sqlite3.Error:
            ok = False
        if not ok:
            raise ValueError(f"{f.name} está dañada en esa copia")
    return [f.name for f in dbs]


def _request_file() -> Path:
    return config.DATA_DIR / "restaurar.json"


def request_restore(folder: str) -> None:
    import json
    folder_of(folder)
    _request_file().write_text(json.dumps({"folder": folder, "at": datetime.now(config.ET).isoformat()}), encoding="utf-8")


def restore_pending() -> dict | None:
    """Al arrancar, antes de abrir ninguna base: si el panel pidió restaurar una copia, se restaura. Si algo falla no se
    cambia nada y se dice. La petición se borra primero: nunca se repite sola en el arranque siguiente."""
    import json
    f = _request_file()
    if not f.exists():
        return None
    try:
        req = json.loads(f.read_text(encoding="utf-8"))
        folder, at = str(req["folder"]), datetime.fromisoformat(req["at"])
    except (OSError, ValueError, KeyError, TypeError):
        folder, at = "", None
    f.unlink(missing_ok=True)
    if at is None or abs((datetime.now(config.ET) - at).total_seconds()) > 900:
        return {"ok": False, "folder": folder, "text": "No se restauró la copia: la petición era antigua o no se podía leer."}
    try:
        check(folder)
        r = restore(folder)
        return {"ok": True, "folder": folder, "text": f"Copia {folder} restaurada. Lo que había antes está en la copia {r['safety_copy']}."}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "folder": folder, "text": f"No se pudo restaurar la copia {folder}: {str(e)[:200]}."}


def restore(folder: str) -> dict:
    """Vuelve a poner una copia. Hazlo con el programa parado: antes guarda el estado actual (por si acaso)."""
    import os
    src = folder_of(folder)
    for f in src.glob("*.db"):  # si algo tiene abierta una base (el programa en marcha), no se toca nada
        for t in (config.DATA_DIR / f.name, config.DATA_DIR / (f.name + "-wal"), config.DATA_DIR / (f.name + "-shm")):
            if t.exists():
                probe = t.with_name(t.name + ".probe")
                try:
                    os.replace(t, probe)
                    os.replace(probe, t)
                except OSError:
                    raise RuntimeError(f"{t.name} está en uso: cierra Paper Desk antes de restaurar una copia") from None
    before = backup_all(label="antes-de-restaurar", keep=0)
    restored = []
    for f in src.glob("*.db"):
        for extra in ("-wal", "-shm"):
            w = config.DATA_DIR / (f.name + extra)
            if w.exists():
                w.unlink()
        shutil.copy2(f, config.DATA_DIR / f.name)
        restored.append(f.name)
    for name in FILES:
        if (src / name).exists():
            shutil.copy2(src / name, config.DATA_DIR / name)
            restored.append(name)
    if (src / "privado").is_dir():
        shutil.copytree(src / "privado", config.PRIVATE_DIR, dirs_exist_ok=True)
        restored.append("privado/")
    return {"restored": restored, "safety_copy": before["folder"]}
