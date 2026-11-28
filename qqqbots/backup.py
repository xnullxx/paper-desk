"""Copias de seguridad de los datos: las bases de cada bot (operaciones, decisiones, ajustes), los bots creados, el
calendario de eventos y tus estrategias privadas. Se hacen solas cada día tras el cierre (se guardan las últimas 14) y
también desde el panel o con `qqq.cmd backup`.

Las bases se copian con la API de copias de SQLite: la copia es correcta aunque el programa esté escribiendo.
No se copian las claves (.env) ni las velas descargadas (se vuelven a descargar).

Restaurar: `qqq.cmd restore <carpeta>` con el programa parado. Antes guarda una copia del estado actual.
"""
from __future__ import annotations

import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from . import config

KEEP = 14
FILES = ("custom_bots.json", "events.json", "calendar.json")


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


def restore(folder: str) -> dict:
    """Vuelve a poner una copia. Hazlo con el programa parado: antes guarda el estado actual (por si acaso)."""
    import os
    src = root() / folder
    if not (folder and src.is_dir() and src.parent == root()):
        raise ValueError(f"no existe la copia «{folder}»")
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
