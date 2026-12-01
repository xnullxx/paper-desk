"""Prepara la carpeta que instala el .exe: el programa, un Python propio (no hace falta tener Python) y sus librerías.

    python instalador/construir.py [--python-zip python-3.12.10-embed-amd64.zip]

Lo usa GitHub Actions (.github/workflows/release.yml) en Windows con Python 3.12. Deja build/PaperDesk y comprueba que carga.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = "3.12.10"
URL = f"https://www.python.org/ftp/python/{PY}/python-{PY}-embed-amd64.zip"
PROGRAMA = ("qqqbots", "comunidad", "LICENSE", "README.md", "CHANGELOG.md", ".env.example", "qqq.cmd")
NUNCA = ("__pycache__", ".env", "qqqbots_data", "privado")


def copiar_programa(dest: Path) -> None:
    for n in PROGRAMA:
        src = ROOT / n
        if src.is_dir():
            shutil.copytree(src, dest / n, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.db", "*.log"))
        else:
            shutil.copy2(src, dest / n)
    for p in dest.rglob("*"):
        assert p.name not in NUNCA, f"no se puede incluir {p}"


def poner_python(dest: Path, zip_path: Path) -> Path:
    py = dest / "python"
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(py)
    if os.name == "nt":  # antes de ejecutarlo: que esté firmado por quien lo hace
        cmd = f"$s = Get-AuthenticodeSignature '{py / 'python.exe'}'; if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'Python Software Foundation') {{ exit 1 }}"
        env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}  # el de PowerShell 7 confunde al de Windows
        subprocess.run(["powershell", "-NoProfile", "-Command", cmd], check=True, env=env)
    pth = next(py.glob("python3*._pth"))
    z = next(py.glob("python3*.zip")).name
    pth.write_text(f"{z}\n.\nLib\\site-packages\n..\nimport site\n", encoding="ascii")  # ".." = la carpeta del programa
    site = py / "Lib" / "site-packages"
    site.mkdir(parents=True)
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "--only-binary=:all:", "--target", str(site), "pip", "-r", str(ROOT / "qqqbots" / "requirements.txt")], check=True)
    return py


def probar(dest: Path, exe: Path) -> None:
    with tempfile.TemporaryDirectory() as t:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "QQQBOTS"))}
        env.update(QQQBOTS_DATA_DIR=t, QQQBOTS_ENV_FILE=os.path.join(t, "vacio.env"), PYTHONDONTWRITEBYTECODE="1")
        Path(env["QQQBOTS_ENV_FILE"]).write_text("", encoding="utf-8")
        subprocess.run([str(exe), "-m", "qqqbots", "selfcheck"], cwd=dest, env=env, check=True)
        subprocess.run([str(exe), "-m", "pip", "--version"], cwd=dest, env=env, check=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--python-zip", type=Path)
    ap.add_argument("--solo-programa", action="store_true", help="sin Python propio (para probar en local)")
    a = ap.parse_args()
    dest = ROOT / "build" / "PaperDesk"
    shutil.rmtree(dest.parent, ignore_errors=True)
    dest.mkdir(parents=True)
    copiar_programa(dest)
    sys.path.insert(0, str(Path(__file__).parent))
    from icono import ico
    (dest / "paperdesk.ico").write_bytes(ico())
    if a.solo_programa:
        probar_exe = Path(sys.executable)
    else:
        if sys.version_info[:2] != tuple(int(x) for x in PY.split(".")[:2]):
            raise SystemExit(f"Hace falta Python {PY[:4]} para que las librerías sean las de ese Python (este es {sys.version.split()[0]}).")
        z = a.python_zip
        if not z:
            z = Path(tempfile.gettempdir()) / f"python-{PY}-embed-amd64.zip"
            urllib.request.urlretrieve(URL, z)
        print("Python:", z.name, hashlib.sha256(z.read_bytes()).hexdigest())
        probar_exe = poner_python(dest, z) / "python.exe"
    probar(dest, probar_exe)
    for p in dest.rglob("__pycache__"):
        shutil.rmtree(p, ignore_errors=True)
    print("Listo:", dest, f"{sum(f.stat().st_size for f in dest.rglob('*') if f.is_file()) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()