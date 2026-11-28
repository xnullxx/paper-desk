@echo off
rem Paper Desk: instalacion en Windows con un doble clic.
rem Crea el entorno de Python (.venv), instala lo necesario, prepara el .env y pone un acceso en el escritorio.
rem Se puede ejecutar otra vez sin miedo: solo actualiza lo que falte.
setlocal
cd /d "%~dp0"
title Paper Desk - instalacion

echo.
echo  ================================================
echo   Paper Desk - instalacion
echo  ================================================
echo.

rem Python estable primero (3.12, 3.11, 3.13, 3.10); si no, el que haya (3.10 o mas nuevo)
set "PY="
for %%v in (3.12 3.11 3.13 3.10) do if not defined PY (py -%%v -c "import sys" >nul 2>nul && set "PY=py -%%v")
if not defined PY (
  where py >nul 2>nul && (py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=py -3")
)
if not defined PY (
  where python >nul 2>nul && (python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=python")
)
if not defined PY (
  echo  No encuentro Python 3.10 o mas nuevo.
  echo  Instalalo desde https://www.python.org/downloads/  ^(marca "Add python.exe to PATH"^)
  echo  y vuelve a hacer doble clic en instalar.cmd.
  echo.
  pause
  exit /b 1
)
for /f "tokens=2" %%v in ('%PY% --version') do set "PYV=%%v"
echo  [1/4] Python %PYV% encontrado.

if not exist ".venv\Scripts\python.exe" (
  echo  [2/4] Creando el entorno de Python ^(.venv^)...
  %PY% -m venv .venv || goto :error
) else (
  echo  [2/4] El entorno .venv ya existe.
)

echo  [3/4] Instalando lo necesario ^(puede tardar un par de minutos^)...
".venv\Scripts\python.exe" -m pip install --upgrade pip -q || goto :error
".venv\Scripts\python.exe" -m pip install -r qqqbots\requirements.txt -q || goto :error

if not exist ".env" (
  copy /y ".env.example" ".env" >nul
  echo  [4/4] Creado .env ^(las claves se ponen luego desde el panel: Ajustes - Conexiones^).
) else (
  echo  [4/4] Tu .env ya existe: no se toca.
)

rem (PAPERDESK_NO_SHORTCUT=1 / PAPERDESK_NO_START=1: sin acceso en el escritorio ni arranque, para pruebas)
if defined PAPERDESK_NO_SHORTCUT goto :noshortcut
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([IO.Path]::Combine([Environment]::GetFolderPath('Desktop'),'Paper Desk.lnk'));" ^
  "$s.TargetPath='%~dp0qqq.cmd'; $s.Arguments='supervise --open'; $s.WorkingDirectory='%~dp0'; $s.Description='Paper Desk: bots en la cuenta paper de Alpaca'; $s.Save()" >nul 2>nul
echo  Acceso "Paper Desk" en el escritorio ^(si no aparece: doble clic en qqq.cmd^).
:noshortcut

echo.
echo  Listo. Para arrancar: doble clic en "Paper Desk" en el escritorio ^(o "qqq.cmd supervise --open"^).
echo  Se abrira el panel en http://127.0.0.1:8050 : conecta alli tu cuenta PAPER de Alpaca.
echo.
if defined PAPERDESK_NO_START exit /b 0
choice /c SN /m "  Arrancar ahora"
if errorlevel 2 exit /b 0
".venv\Scripts\python.exe" -m qqqbots supervise --open
exit /b 0

:error
echo.
echo  Algo ha fallado ^(mira el mensaje de arriba^). Comprueba la conexion a internet y vuelve a probar.
pause
exit /b 1
