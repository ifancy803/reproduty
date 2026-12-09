$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "docker_path.ps1")
$docker = Resolve-ReproDutyDocker
$compose = Resolve-ReproDutyCompose
Push-Location $projectRoot
try {
    Write-Output "== Docker services =="
    & $compose -p reproduty ps
    Write-Output "`n== Application health =="
    $health = Invoke-RestMethod "http://127.0.0.1:8787/api/health" -TimeoutSec 10
    $health | ConvertTo-Json -Depth 5
} finally {
    Pop-Location
}
