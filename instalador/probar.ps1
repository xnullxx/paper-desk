# Prueba de verdad del instalador, en una máquina limpia (GitHub Actions). No lo uses donde tengas Paper Desk instalado.
param([Parameter(Mandatory)][string]$Setup, [Parameter(Mandatory)][string]$Version)
$ErrorActionPreference = "Stop"
if (-not $env:GITHUB_ACTIONS) { throw "Esta prueba instala y desinstala Paper Desk: solo se ejecuta en GitHub Actions." }

$dir = Join-Path $env:LOCALAPPDATA "Programs\Paper Desk"
$py = Join-Path $dir "python\python.exe"
$url = "http://127.0.0.1:8050/api/v2"

function Paso($t) { Write-Host "== $t" }
function Exige($ok, $t) { if (-not $ok) { throw "FALLO: $t" } else { Write-Host "   ok: $t" } }
function Ejecutar($exe, $arg) {
  $p = Start-Process $exe -ArgumentList $arg -PassThru
  if (-not $p.WaitForExit(300000)) { $p.Kill(); throw "No termina: $exe" }
  return $p.ExitCode
}
function Instalar($tareas) { Ejecutar (Resolve-Path $Setup).Path "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /TASKS=`"$tareas`" /LOG=`"$env:RUNNER_TEMP\instalar.log`"" }
function Vivo { try { (Invoke-RestMethod "$url/version" -TimeoutSec 4).version } catch { $null } }
function Esperar($cond, $seg) { for ($i = 0; $i -lt $seg; $i++) { if (& $cond) { return $true }; Start-Sleep 1 }; return $false }
function Procesos { @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" | Where-Object { $_.ExecutablePath -like "$dir*" }) }
function Programa($arg) { Push-Location $dir; try { & $py -m qqqbots @arg | Out-Host; return $LASTEXITCODE } finally { Pop-Location } }

try {
  Paso "Instalar"
  Exige ((Instalar "desktopicon") -eq 0) "el instalador termina bien"
  foreach ($f in "qqqbots\__init__.py", "python\python.exe", "python\pythonw.exe", ".env", "paperdesk.ico", "unins000.exe") { Exige (Test-Path (Join-Path $dir $f)) "está $f" }
  Exige (Test-Path (Join-Path ([Environment]::GetFolderPath("Desktop")) "Paper Desk.lnk")) "acceso en el escritorio"
  Exige (Test-Path (Join-Path ([Environment]::GetFolderPath("Programs")) "Paper Desk\Paper Desk.lnk")) "acceso en el menú Inicio"
  Exige ((Programa @("selfcheck")) -eq 0) "todo carga con el Python incluido"
  Push-Location $dir; & $py -m pip --version | Out-Host; $pip = $LASTEXITCODE; Pop-Location
  Exige ($pip -eq 0) "pip funciona (hace falta para actualizar)"

  Paso "Arrancar en segundo plano, como el acceso del escritorio"
  Start-Process (Join-Path $dir "python\pythonw.exe") -ArgumentList "-m qqqbots app" -WorkingDirectory $dir
  Exige (Esperar { Vivo } 90) "el panel responde"
  Exige ((Vivo) -eq $Version) "es la versión $Version"
  Exige ((Invoke-WebRequest "http://127.0.0.1:8050/" -UseBasicParsing).StatusCode -eq 200) "se abre la página"
  Exige ((Invoke-RestMethod "$url/ops").supervised) "funciona con supervisor"
  Exige (-not (Invoke-RestMethod "$url/update").blocked) "se puede actualizar desde el panel"

  Paso "Reinstalar encima con el programa abierto: lo cierra y conserva tus datos"
  Set-Content (Join-Path $dir "qqqbots_data\mio.txt") "datos"
  Add-Content (Join-Path $dir ".env") "`nPRUEBA=1"
  Set-Content (Join-Path $dir "qqqbots\viejo_que_sobra.py") "x = 1"
  Exige ((Instalar "") -eq 0) "se reinstala"
  Exige (-not (Vivo)) "cerró el programa"
  Exige (Test-Path (Join-Path $dir "qqqbots_data\mio.txt")) "los datos siguen"
  Exige ((Get-Content (Join-Path $dir ".env") -Raw) -match "PRUEBA=1") "tu .env no se toca"
  Exige (-not (Test-Path (Join-Path $dir "qqqbots\viejo_que_sobra.py"))) "no quedan archivos de la versión anterior"

  Paso "Cerrar"
  Start-Process (Join-Path $dir "python\pythonw.exe") -ArgumentList "-m qqqbots app" -WorkingDirectory $dir
  Exige (Esperar { Vivo } 90) "vuelve a arrancar"
  Exige ((Programa @("stop")) -eq 0) "stop"
  Exige (Esperar { (Procesos).Count -eq 0 } 40) "no queda ningún proceso"

  Paso "Desinstalar"
  Exige ((Ejecutar (Join-Path $dir "unins000.exe") "/VERYSILENT /SUPPRESSMSGBOXES") -eq 0) "el desinstalador termina bien"
  Exige (Esperar { -not (Test-Path (Join-Path $dir "python")) } 60) "se quita el programa"
  Exige (-not (Test-Path (Join-Path $dir "qqqbots"))) "se quitan sus archivos"
  Exige (Test-Path (Join-Path $dir "qqqbots_data\mio.txt")) "tus datos se quedan"
  Exige (Test-Path (Join-Path $dir ".env")) "tu .env se queda"
  Write-Host "`nTodo bien."
}
catch {
  Write-Host $_
  foreach ($f in "$env:RUNNER_TEMP\instalar.log", (Join-Path $dir "qqqbots_data\logs\supervisor.log"), (Join-Path $dir "qqqbots_data\logs\paperdesk.log")) { if (Test-Path $f) { Write-Host "---- $f"; Get-Content $f -Tail 40 } }
  throw
}
