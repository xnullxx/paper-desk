#!/usr/bin/env bash
# Paper Desk: instalación en Mac o Linux.   chmod +x instalar.sh qqq.sh && ./instalar.sh
# Crea el entorno de Python (.venv), instala lo necesario y prepara el .env. Se puede ejecutar otra vez sin miedo.
set -euo pipefail
cd "$(dirname "$0")"

echo
echo "  Paper Desk - instalación"
echo

PY=""
for c in python3.12 python3.11 python3.10 python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ]; then
  echo "  No encuentro Python 3.10 o más nuevo."
  echo "  Mac: brew install python@3.12   ·   Ubuntu/Debian: sudo apt install python3 python3-venv"
  exit 1
fi
echo "  [1/4] $($PY --version) encontrado."

if [ ! -x .venv/bin/python ]; then
  echo "  [2/4] Creando el entorno de Python (.venv)..."
  "$PY" -m venv .venv || { echo "  En Ubuntu/Debian instala antes: sudo apt install python3-venv"; exit 1; }
else
  echo "  [2/4] El entorno .venv ya existe."
fi

echo "  [3/4] Instalando lo necesario (puede tardar un par de minutos)..."
.venv/bin/python -m pip install --upgrade pip -q
.venv/bin/python -m pip install -r qqqbots/requirements.txt -q

if [ ! -f .env ]; then
  cp .env.example .env
  chmod 600 .env
  echo "  [4/4] Creado .env (las claves se ponen luego desde el panel: Ajustes → Conexiones)."
else
  echo "  [4/4] Tu .env ya existe: no se toca."
fi
chmod +x qqq.sh 2>/dev/null || true

echo
echo "  Listo. Para arrancar:  ./qqq.sh supervise --open"
echo "  Se abrirá el panel en http://127.0.0.1:8050 : conecta allí tu cuenta PAPER de Alpaca."
echo
