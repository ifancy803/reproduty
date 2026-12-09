param(
    [switch]$NoTls
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $projectRoot ".env.production"
. (Join-Path $PSScriptRoot "docker_path.ps1")
$docker = Resolve-ReproDutyDocker
$compose = Resolve-ReproDutyCompose

if (-not (Test-Path -LiteralPath $envFile)) {
    throw "缺少 .env.production。请先复制 .env.production.example 并填写飞书凭据。"
}

Push-Location $projectRoot
try {
    & $docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Docker 守护进程未运行。请先启动 Docker Desktop 并等待引擎就绪。"
    }
    if ($NoTls) {
        & $compose -p reproduty up -d --build
        if ($LASTEXITCODE -ne 0) { throw "docker compose up 失败。" }
        & $compose -p reproduty ps
    } else {
        & $compose -p reproduty --env-file .env.production -f docker-compose.yml -f docker-compose.tls.yml up -d --build
        if ($LASTEXITCODE -ne 0) { throw "docker compose up 失败。" }
        & $compose -p reproduty --env-file .env.production -f docker-compose.yml -f docker-compose.tls.yml ps
    }
} finally {
    Pop-Location
}
