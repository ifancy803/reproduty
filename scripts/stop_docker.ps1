$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "docker_path.ps1")
$docker = Resolve-ReproDutyDocker
$compose = Resolve-ReproDutyCompose
Push-Location $projectRoot
try {
    & $compose -p reproduty down
    if ($LASTEXITCODE -ne 0) { throw "docker compose down 失败。" }
} finally {
    Pop-Location
}
