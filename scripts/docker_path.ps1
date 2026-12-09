function Resolve-ReproDutyDocker {
    param(
        [switch]$AllowMissing
    )

    if ($env:REPRODUTY_DOCKER_CLI -and (Test-Path -LiteralPath $env:REPRODUTY_DOCKER_CLI)) {
        return $env:REPRODUTY_DOCKER_CLI
    }

    $command = Get-Command docker.exe -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($command) {
        return $command.Source
    }

    $candidates = @(
        "F:\Docker\DockerDesktop\resources\bin\docker.exe",
        "C:\Program Files\Docker\Docker\resources\bin\docker.exe"
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) {
            return $candidate
        }
    }

    if ($AllowMissing) {
        return $null
    }
    throw "未找到 Docker CLI。请先安装 Docker Desktop，或设置 REPRODUTY_DOCKER_CLI。"
}

function Resolve-ReproDutyCompose {
    param(
        [switch]$AllowMissing
    )

    if (
        $env:REPRODUTY_DOCKER_COMPOSE -and
        (Test-Path -LiteralPath $env:REPRODUTY_DOCKER_COMPOSE)
    ) {
        return $env:REPRODUTY_DOCKER_COMPOSE
    }

    $command = Get-Command docker-compose.exe -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($command) {
        return $command.Source
    }

    $docker = Resolve-ReproDutyDocker -AllowMissing
    if ($docker) {
        $dockerBin = Split-Path -Parent $docker
        $dockerResources = Split-Path -Parent $dockerBin
        $candidates = @(
            (Join-Path $dockerResources "cli-plugins\docker-compose.exe"),
            (Join-Path $dockerBin "docker-compose.exe")
        )
        foreach ($candidate in $candidates) {
            if (Test-Path -LiteralPath $candidate) {
                return $candidate
            }
        }
    }

    if ($AllowMissing) {
        return $null
    }
    throw "未找到 Docker Compose。请完成 Docker Desktop 安装，或设置 REPRODUTY_DOCKER_COMPOSE。"
}
