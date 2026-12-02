<#
.SYNOPSIS
  Publica pod_gen en tu red privada de Tailscale, con HTTPS, para usarla desde el celular.

  Usa el puerto 8443 y no toca lo que ya este publicado (Audix usa el 443).
  Queda publicado aunque reinicies la PC. pod_gen tiene que estar abierta (iniciar.bat).

.NOTAS
  - Requiere Tailscale instalado, con sesion iniciada y HTTPS activado
    (ver audix\deploy\windows\2-instalar-tailscale.ps1).
  - Antes crea la clave con .\1-crear-clave.ps1.
  - Si Tailscale responde "access denied", abri PowerShell como administrador.
  - No usa Funnel: la direccion solo responde a tus dispositivos.

.EJEMPLO
  .\2-publicar-celular.ps1
#>

param(
    [int]$Puerto = 8010,
    [int]$PuertoHttps = 8443
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Fallar { param([string]$m) Write-Host "  [ERROR] $m" -ForegroundColor Red; exit 1 }

$PodGenDir = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$DataDir = if ($env:POD_GEN_DATA_DIR) { $env:POD_GEN_DATA_DIR } else { "C:\pod_gen-data" }
# La clave puede seguir junto al codigo hasta que la app arranque y la mueva.
if (-not (Test-Path "$DataDir\_seguridad\clave.json") -and -not (Test-Path "$PodGenDir\_seguridad\clave.json")) {
    Fallar "Primero crea la clave con .\1-crear-clave.ps1"
}

$Tailscale = "$env:ProgramFiles\Tailscale\tailscale.exe"
if (-not (Test-Path $Tailscale)) {
    $Comando = Get-Command tailscale -ErrorAction SilentlyContinue
    if (-not $Comando) { Fallar "No encontre Tailscale. Instalalo y volve a ejecutar este script." }
    $Tailscale = $Comando.Source
}

$ErrorActionPreference = "Continue"
$Texto = & $Tailscale status --json | Out-String
if ($LASTEXITCODE -ne 0) { Fallar "Tailscale no responde. Abrilo e inicia sesion." }
$Estado = ConvertFrom-Json $Texto
if ($Estado.BackendState -ne "Running") { Fallar "Tailscale no esta conectado. Abrilo e inicia sesion." }

& $Tailscale serve --bg "--https=$PuertoHttps" "http://127.0.0.1:$Puerto"
if ($LASTEXITCODE -ne 0) {
    Fallar "Fallo 'tailscale serve'. Revisa que HTTPS este activado en https://login.tailscale.com/admin/dns"
}

$Nombre = $Estado.Self.DNSName.TrimEnd(".")
$Direccion = "https://${Nombre}:$PuertoHttps"
Write-Host ""
Write-Host "  [OK] pod_gen publicada en tu red privada:" -ForegroundColor Green
Write-Host "       $Direccion"
Write-Host ""
Write-Host "  En el celular, con Tailscale conectado:"
Write-Host "    1. Abri Chrome en esa direccion e ingresa tu clave."
Write-Host "    2. Menu de Chrome, 'Agregar a pantalla principal'."
Write-Host ""
Write-Host "  Para dejar de publicarla: tailscale serve --https=$PuertoHttps off"
Write-Host ""
