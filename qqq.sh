#!/usr/bin/env bash
# Lanza Paper Desk (Mac/Linux) con el Python del .venv del proyecto. Uso:  ./qqq.sh run  |  ./qqq.sh supervise --open
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "No existe .venv. Instálalo con:  ./instalar.sh"
  exit 1
fi
exec .venv/bin/python -m qqqbots "$@"
