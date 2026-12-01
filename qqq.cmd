@echo off
rem Lanza qqqbots con el Python del .venv del proyecto. Uso:  .\qqq.cmd run  |  .\qqq.cmd sim --days 10 --web
setlocal
cd /d "%~dp0"
rem instalado con el instalador de Windows: trae su propio Python
if not exist ".venv\Scripts\python.exe" if exist "python\python.exe" (
  "python\python.exe" -m qqqbots %*
  exit /b
)
if not exist ".venv\Scripts\python.exe" (
  echo No existe .venv. Crealo con:  python -m venv .venv  y  .venv\Scripts\pip install -r qqqbots\requirements.txt
  exit /b 1
)
".venv\Scripts\python.exe" -m qqqbots %*
