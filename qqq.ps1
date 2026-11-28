# Lanza qqqbots con el Python del entorno virtual del proyecto (.venv).
#   .\qqq.ps1 run                    bots en vivo contra Alpaca PAPER + panel en http://127.0.0.1:8050
#   .\qqq.ps1 dashboard              solo el panel
#   .\qqq.ps1 telegram-setup         conecta tu chat de Telegram
#   .\qqq.ps1 check                  comprueba las claves de Alpaca
$ErrorActionPreference = 'Stop'
$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = Join-Path $projectDir '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
    Write-Error "No existe .venv. Créalo con:  python -m venv .venv; .\.venv\Scripts\pip install -r qqqbots\requirements.txt"
    exit 1
}
Push-Location $projectDir
try { & $py -m qqqbots @args; exit $LASTEXITCODE } finally { Pop-Location }
