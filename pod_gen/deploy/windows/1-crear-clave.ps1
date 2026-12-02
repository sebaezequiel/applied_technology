<#
.SYNOPSIS
  Crea o cambia la clave para entrar a pod_gen desde el celular.

  La clave se pide dos veces y no se muestra al escribir. No se guarda en claro:
  en disco queda solo un derivado (scrypt) en C:\pod_gen-data\_seguridad.
  Cambiar la clave cierra todas las sesiones abiertas (celular incluido).

.NOTAS
  - No hace falta ser administrador ni reiniciar pod_gen: la clave rige al instante.

.EJEMPLO
  .\1-crear-clave.ps1
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$PodGenDir = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$PythonExe = "$PodGenDir\.venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    Write-Host "  [ERROR] No encontre el entorno virtual. Abri una vez iniciar.bat y repeti." -ForegroundColor Red
    exit 1
}

Push-Location $PodGenDir
try {
    & $PythonExe -m podgen.seguridad
    $Resultado = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $Resultado
