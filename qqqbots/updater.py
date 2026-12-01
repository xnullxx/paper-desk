"""Actualizar Paper Desk desde el panel, con copia y vuelta atrás.

Las versiones se publican en GitHub (Releases) con un zip y sus sumas SHA-256. Al actualizar:
  1. se hace una copia de seguridad de los datos,
  2. se descarga el zip, se comprueba su suma y que todo el código compila,
  3. se guardan los archivos actuales en `versiones/` y se ponen los nuevos (nunca se tocan .env, datos ni privado/),
  4. el programa se reinicia; antes de arrancar se instalan las dependencias si cambian y se prueba que carga,
  5. si no carga, o se cae dos veces nada más arrancar, vuelve solo a la versión anterior.

Solo se conecta a GitHub cuando pulsas el botón. No se actualiza si la carpeta es un repositorio de git (ahí se usa git).
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

from . import config

log = logging.getLogger("qqqbots")
REPO = "xnullxx/paper-desk"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
MAX_ZIP = 60_000_000
KEEP_VERSIONS = 3
PROTECTED = {".env", "qqqbots_data", "privado", ".venv", "venv", "python", ".git", "versiones"}  # nunca se tocan
CLEAN_DIRS = ("qqqbots", "comunidad")  # aquí sí se quitan los archivos que ya no existen en la versión nueva
OK_AFTER_S = 120


class UpdateError(Exception):
    """Con un mensaje para la persona."""


def _root() -> Path:
    return config.ROOT


def _state_file() -> Path:
    return config.DATA_DIR / "update.json"


def state() -> dict:
    try:
        x = json.loads(_state_file().read_text(encoding="utf-8"))
        return x if isinstance(x, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(x: dict) -> None:
    tmp = _state_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(x, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, _state_file())


def parse_version(v: str) -> tuple[int, ...]:
    m = re.fullmatch(r"v?(\d+)\.(\d+)(?:\.(\d+))?", str(v or "").strip())
    if not m:
        raise UpdateError("La versión publicada no tiene un número válido.")
    return tuple(int(x or 0) for x in m.groups())


def current() -> str:
    from . import __version__
    return __version__


def blocked() -> str | None:
    """Por qué no se puede actualizar desde aquí, o None."""
    if (_root() / ".git").exists():
        return "Esta carpeta es un repositorio de git: actualiza con git o GitHub Desktop (Fetch y Pull). Así no se pisa nada tuyo."
    if Path("/.dockerenv").exists():
        return "Está en Docker: actualiza con «docker compose build --pull» y «docker compose up -d»."
    if not os.access(_root(), os.W_OK):
        return "No se puede escribir en la carpeta del programa."
    return None


def _get(url: str, limit: int = 2_000_000) -> bytes:
    import requests
    if not re.match(r"https://(?:api\.github\.com|github\.com|objects\.githubusercontent\.com|release-assets\.githubusercontent\.com)/", url):
        raise UpdateError("Dirección de descarga no permitida.")
    with requests.get(url, timeout=30, stream=True, headers={"User-Agent": "paper-desk", "Accept": "application/vnd.github+json" if "api.github" in url else "*/*"}) as r:
        if r.status_code == 404:
            raise UpdateError("Todavía no hay ninguna versión publicada.")
        if r.status_code != 200:
            raise UpdateError(f"GitHub respondió {r.status_code}. Prueba más tarde.")
        out = b""
        for chunk in r.iter_content(65536):
            out += chunk
            if len(out) > limit:
                raise UpdateError("La descarga es más grande de lo esperado: no sigo.")
        return out


def check(get=_get) -> dict:
    """Última versión publicada: {"current", "latest", "newer", "notes", "zip", "sums"}."""
    try:
        d = json.loads(get(API))
    except UpdateError:
        raise
    except Exception:  # noqa: BLE001
        raise UpdateError("No pude consultar GitHub. Revisa tu conexión.") from None
    tag = str(d.get("tag_name") or "")
    new = parse_version(tag)
    assets = {str(a.get("name")): str(a.get("browser_download_url")) for a in d.get("assets") or []}
    ver = ".".join(map(str, new))
    z = next((u for n, u in assets.items() if n == f"paper-desk-{ver}.zip"), None)
    return {"current": current(), "latest": ver, "newer": new > parse_version(current()), "notes": str(d.get("body") or "")[:6000],
            "published": str(d.get("published_at") or "")[:10], "zip": z, "sums": assets.get("SHA256SUMS.txt")}


def _entries(data: bytes) -> dict[str, bytes]:
    """Archivos del zip, sin su carpeta raíz. Rechaza rutas que se salgan o que toquen lo tuyo."""
    out: dict[str, bytes] = {}
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UpdateError("El archivo descargado no es válido.") from None
    with z:
        if sum(i.file_size for i in z.infolist()) > 4 * MAX_ZIP:
            raise UpdateError("El archivo descargado no es válido (demasiado grande).")
        for i in z.infolist():
            if i.is_dir():
                continue
            p = PurePosixPath(i.filename.replace("\\", "/"))
            parts = p.parts[1:]
            if not parts:
                continue
            if p.is_absolute() or ".." in p.parts or any(":" in x for x in p.parts):
                raise UpdateError("El archivo descargado no es válido (rutas extrañas).")
            if parts[0] in PROTECTED:
                continue
            out["/".join(parts)] = z.read(i)
    if "qqqbots/__init__.py" not in out or "qqqbots/__main__.py" not in out:
        raise UpdateError("El archivo descargado no es Paper Desk.")
    return out


def _compile(files: dict[str, bytes]) -> None:
    with tempfile.TemporaryDirectory() as t:
        for name, b in files.items():
            if name.endswith(".py"):
                f = Path(t) / name.replace("/", "__")
                f.write_bytes(b)
                try:
                    py_compile.compile(str(f), cfile=str(f) + "c", doraise=True)
                except py_compile.PyCompileError:
                    raise UpdateError(f"La versión nueva tiene un error en {name}: no se instala.") from None


def apply(info: dict, get=_get, backup=None, now: datetime | None = None) -> dict:
    """Descarga e instala la versión de `info` (de check). No reinicia: de eso se encarga quien llama."""
    why = blocked()
    if why:
        raise UpdateError(why)
    if not info.get("newer"):
        raise UpdateError("Ya tienes la última versión.")
    if not info.get("zip") or not info.get("sums"):
        raise UpdateError("Esa versión no trae los archivos para actualizar desde aquí. Descárgala a mano de GitHub.")
    sums = get(info["sums"]).decode("utf-8", "replace")
    name = f"paper-desk-{info['latest']}.zip"
    m = re.search(rf"^([0-9a-f]{{64}})\s+\*?{re.escape(name)}$", sums, re.M)
    if not m:
        raise UpdateError("Falta la suma de comprobación de esa versión: no se instala.")
    data = get(info["zip"], MAX_ZIP)
    if hashlib.sha256(data).hexdigest() != m[1]:
        raise UpdateError("La descarga no coincide con su suma de comprobación: no se instala.")
    files = _entries(data)
    v = re.search(rb'__version__ = "([^"]+)"', files["qqqbots/__init__.py"])
    if not v or parse_version(v[1].decode()) != parse_version(info["latest"]):
        raise UpdateError("El contenido no es de esa versión: no se instala.")
    _compile(files)
    if backup is None:
        from .backup import backup_all as backup
    b = backup(label=f"antes-de-{info['latest']}", keep=0)
    at, old = now or datetime.now(config.ET), current()
    snap = _root() / "versiones" / f"{old}_{at.strftime('%Y%m%d_%H%M%S_%f')}"
    req = _root() / "qqqbots" / "requirements.txt"
    pip = not req.exists() or req.read_bytes().replace(b"\r\n", b"\n") != files.get("qqqbots/requirements.txt", b"").replace(b"\r\n", b"\n")
    _swap(files, snap)
    _save_state({"state": "puesta", "from": old, "to": info["latest"], "folder": snap.name, "at": at.isoformat(), "pip": pip, "backup": (b or {}).get("folder"), "crashes": 0})
    _prune()
    return state()


def _swap(files: dict[str, bytes], snap: Path) -> None:
    """Guarda lo que hay en `snap` y pone los archivos nuevos. Si algo falla a medias, lo deja como estaba."""
    root = _root()
    stale = []
    for d in CLEAN_DIRS:
        for f in (root / d).rglob("*") if (root / d).is_dir() else []:
            rel = f.relative_to(root).as_posix()
            if f.is_file() and "__pycache__" not in f.parts and rel not in files:
                stale.append(rel)
    added = [n for n in files if not (root / n).exists()]
    snap.mkdir(parents=True)
    for n in [*files, *stale]:
        src = root / n
        if src.exists():
            dst = snap / "archivos" / n
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    (snap / "manifest.json").write_text(json.dumps({"version": current(), "added": added, "stale": stale}, ensure_ascii=False), encoding="utf-8")
    try:
        for n, b in files.items():
            dst = root / n
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".nuevo")
            tmp.write_bytes(b)
            os.replace(tmp, dst)
        for n in stale:
            (root / n).unlink(missing_ok=True)
    except OSError as e:
        _restore_files(snap)
        raise UpdateError(f"No se pudieron cambiar los archivos ({str(e)[:100]}): se ha dejado todo como estaba.") from None


def _restore_files(snap: Path) -> None:
    root = _root()
    man = json.loads((snap / "manifest.json").read_text(encoding="utf-8"))
    for n in man.get("added", []):
        if n.split("/")[0] not in PROTECTED and ".." not in n:
            (root / n).unlink(missing_ok=True)
    base = snap / "archivos"
    for f in base.rglob("*"):
        if f.is_file():
            dst = root / f.relative_to(base)
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".nuevo")
            shutil.copy2(f, tmp)
            os.replace(tmp, dst)


def can_rollback() -> dict | None:
    """La versión a la que se puede volver: {"version", "folder"} o None."""
    s = state()
    snap = _root() / "versiones" / str(s.get("folder") or "")
    if s.get("state") in ("puesta", "prueba", "ok") and s.get("folder") and (snap / "manifest.json").exists():
        return {"version": s.get("from"), "folder": s["folder"]}
    return None


def rollback(why: str = "manual") -> str:
    """Vuelve a poner la versión anterior. Devuelve cuál es."""
    r = can_rollback()
    if not r:
        raise UpdateError("No hay ninguna versión anterior guardada.")
    _restore_files(_root() / "versiones" / r["folder"])
    s = state()
    _save_state({**s, "state": "vuelta", "why": why, "pip": bool(s.get("pip_done")), "pip_done": False})
    log.warning("Actualización: vuelvo a la versión %s (%s)", r["version"], why)
    return str(r["version"])


def _prune() -> None:
    base = _root() / "versiones"
    for d in sorted((x for x in base.iterdir() if x.is_dir()), key=lambda x: x.stat().st_mtime)[:-KEEP_VERSIONS]:
        shutil.rmtree(d, ignore_errors=True)


# ============================================================================= al arrancar

def _pip(run=subprocess.run) -> bool:
    r = run([sys.executable, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", str(_root() / "qqqbots" / "requirements.txt")], cwd=_root(), timeout=900)
    return r.returncode == 0


def _selfcheck(run=subprocess.run) -> bool:
    with tempfile.TemporaryDirectory() as t:
        env = {**os.environ, "QQQBOTS_DATA_DIR": t, "QQQBOTS_ENV_FILE": os.path.join(t, "vacio.env"), "QQQBOTS_SUPERVISED": ""}
        Path(env["QQQBOTS_ENV_FILE"]).write_text("", encoding="utf-8")
        try:
            return run([sys.executable, "-m", "qqqbots", "selfcheck"], cwd=_root(), env=env, timeout=180).returncode == 0
        except subprocess.TimeoutExpired:
            return False


def pre_start(run=subprocess.run, notify=lambda t: None) -> str | None:
    """Antes de arrancar el programa: termina una actualización pendiente (dependencias y prueba) o la deshace.
    Devuelve un texto si ha pasado algo."""
    s = state()
    st = s.get("state")
    if st == "vuelta" and s.get("pip"):  # tras volver atrás, las dependencias de antes
        try:
            _pip(run)
        except Exception:  # noqa: BLE001
            log.exception("No pude reinstalar las dependencias")
        _save_state({**s, "pip": False})
        return None
    if st != "puesta":
        return None
    ok = True
    try:
        if s.get("pip"):
            ok = _pip(run)
            s = {**s, "pip_done": True}
            _save_state(s)
        ok = ok and _selfcheck(run)
    except Exception:  # noqa: BLE001
        log.exception("Actualización: la prueba falló")
        ok = False
    if ok:
        _save_state({**s, "state": "prueba"})
        return None
    v = rollback("la versión nueva no carga")
    pre_start(run)
    text = f"⚠️ La actualización a la versión {s.get('to')} no funciona en este ordenador: he vuelto a la {v}."
    notify(text)
    return text


def crashed(seconds: float, notify=lambda t: None) -> bool:
    """El programa se ha caído a los `seconds` de arrancar. Si está recién actualizado y es la segunda vez, vuelve atrás."""
    s = state()
    if s.get("state") != "prueba" or seconds > OK_AFTER_S:
        return False
    n = int(s.get("crashes") or 0) + 1
    _save_state({**s, "crashes": n})
    if n < 2:
        return False
    v = rollback("se caía al arrancar")
    notify(f"⚠️ La versión {s.get('to')} se caía al arrancar: he vuelto a la {v}.")
    return True


def confirm() -> None:
    """El programa lleva un rato funcionando con la versión nueva: ya no se deshace sola."""
    s = state()
    if s.get("state") == "prueba":
        _save_state({**s, "state": "ok"})
        log.info("Actualización a la %s confirmada", s.get("to"))


def selfcheck() -> None:
    """Carga todos los módulos y monta el panel. Lanza si algo falla."""
    import importlib
    import pkgutil

    import qqqbots
    for m in pkgutil.iter_modules(qqqbots.__path__):
        if m.name != "__main__":
            importlib.import_module(f"qqqbots.{m.name}")
    from .web import create_app
    create_app()
