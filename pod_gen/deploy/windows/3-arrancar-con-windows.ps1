<#
.SYNOPSIS
  Hace que pod_gen arranque sola, sin ventana, al iniciar sesion en Windows.

  Crea un acceso directo en tu carpeta de Inicio y abre pod_gen en el momento.
  Volver a ejecutarlo la reinicia (hace falta despues de actualizar el codigo).

.NOTAS
  - No hace falta ser administrador.
  - Arranca cuando inicias sesion, no con la PC en la pantalla de bloqueo inicial.
  - Los mensajes de la app quedan en C:\pod_gen-data\_registro\pod_gen.log

.EJEMPLO
  .\3-arrancar-con-windows.ps1

.EJEMPLO
  .\3-arrancar-con-windows.ps1 -Quitar
#>

param(
    [switch]$Quitar
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Fallar { param([string]$m) Write-Host "  [ERROR] $m" -ForegroundColor Red; exit 1 }

$Puerto = 8010
$PodGenDir = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$PythonW = "$PodGenDir\.venv\Scripts\pythonw.exe"
$Acceso = Join-Path ([Environment]::GetFolderPath("Startup")) "pod_gen.lnk"

# Solo las dos formas en que se abre pod_gen (este script e iniciar.bat).
$EsPodGen = '\s-m\s+(podgen\.fondo|uvicorn\s+--factory\s+podgen\.api:app_local)(\s|$)'

function Cerrar-PodGen {
    $Conexiones = @(Get-NetTCPConnection -LocalPort $Puerto -State Listen -ErrorAction SilentlyContinue)
    foreach ($c in $Conexiones) {
        $p = Get-CimInstance Win32_Process -Filter "ProcessId=$($c.OwningProcess)"
        if (-not $p) { continue }
        if ($p.CommandLine -notmatch $EsPodGen) { Fallar "Otro programa usa el puerto $Puerto." }
        Stop-Process -Id $p.ProcessId -Force
    }
    for ($i = 0; $i -lt 20; $i++) {
        if (-not (Get-NetTCPConnection -LocalPort $Puerto -State Listen -ErrorAction SilentlyContinue)) { return }
        Start-Sleep -Milliseconds 500
    }
    Fallar "No pude cerrar la pod_gen que estaba abierta."
}

if ($Quitar) {
    if (Test-Path $Acceso) { Remove-Item $Acceso }
    Cerrar-PodGen
    Write-Host "  [OK] pod_gen ya no arranca con Windows y quedo cerrada." -ForegroundColor Green
    exit 0
}

if (-not (Test-Path $PythonW)) {
    Fallar "No encontre el entorno virtual. Abri una vez iniciar.bat y repeti."
}

$Atajo = (New-Object -ComObject WScript.Shell).CreateShortcut($Acceso)
$Atajo.TargetPath = $PythonW
$Atajo.Arguments = "-m podgen.fondo"
$Atajo.WorkingDirectory = $PodGenDir
$Atajo.Description = "pod_gen en segundo plano"
$Atajo.Save()

Cerrar-PodGen
Start-Process -FilePath $PythonW -ArgumentList "-m", "podgen.fondo" -WorkingDirectory $PodGenDir

$Abierta = $false
for ($i = 0; $i -lt 60 -and -not $Abierta; $i++) {
    Start-Sleep -Milliseconds 500
    $Abierta = [bool](Get-NetTCPConnection -LocalPort $Puerto -State Listen -ErrorAction SilentlyContinue)
}
if (-not $Abierta) { Fallar "pod_gen no arranco. Revisa C:\pod_gen-data\_registro\pod_gen.log" }

Write-Host ""
Write-Host "  [OK] pod_gen esta abierta y arrancara sola al iniciar sesion." -ForegroundColor Green
Write-Host "       En esta PC: http://127.0.0.1:$Puerto"
Write-Host "  Para reiniciarla, ejecuta este script de nuevo. Para quitarla, agrega -Quitar."
Write-Host ""
