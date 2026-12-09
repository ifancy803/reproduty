param(
    [string]$OutputPath = ""
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not $OutputPath) {
    $OutputPath = Join-Path (Split-Path -Parent $projectRoot) "科研复现值班号-交付包.zip"
}
$OutputPath = [IO.Path]::GetFullPath($OutputPath)
$outputDir = Split-Path -Parent $OutputPath
if (-not (Test-Path -LiteralPath $outputDir)) {
    New-Item -ItemType Directory -Force -Path $outputDir | Out-Null
}

$temporaryZip = Join-Path $outputDir ("reproduty-delivery-{0}.zip" -f ([guid]::NewGuid().ToString("N")))
try {
    Push-Location $projectRoot
    try {
        & tar.exe -a -c -f $temporaryZip `
            --exclude=.git `
            --exclude=.env `
            --exclude=.env.production `
            --exclude=.venv `
            --exclude=.venv312 `
            --exclude=data `
            --exclude=backend/build `
            --exclude=backend/dist `
            --exclude=backend/*.egg-info `
            --exclude=backend/.pytest_cache `
            --exclude=frontend/node_modules `
            --exclude=frontend/dist `
            --exclude=frontend/*.tsbuildinfo `
            --exclude=frontend/vite.config.js `
            --exclude=frontend/vite.config.d.ts `
            --exclude=__pycache__ `
            --exclude=.pytest_cache `
            --exclude="*.log" `
            -C $projectRoot .
        if ($LASTEXITCODE -ne 0) {
            throw "创建交付压缩包失败。"
        }
    } finally {
        Pop-Location
    }

    $entries = @(& tar.exe -tf $temporaryZip)
    if ($LASTEXITCODE -ne 0) {
        throw "读取交付压缩包失败。"
    }

    $required = @(
        "./README.md",
        "./Dockerfile",
        "./docker-compose.yml",
        "./backend/app/main.py",
        "./backend/app/graph.py",
        "./frontend/src/App.tsx",
        "./fixtures/success/main.py",
        "./fixtures/time-series-forecasting/main.py",
        "./scripts/install_windows_docker.ps1",
        "./scripts/test_api_scenarios.ps1",
        "./scripts/test_container_acceptance.ps1"
    )
    foreach ($entry in $required) {
        if ($entry -notin $entries) {
            throw "交付包缺少必要文件：$entry"
        }
    }

    $forbiddenPatterns = @(
        "(^|/)\.env$",
        "(^|/)\.env\.production$",
        "(^|/)data/",
        "(^|/)\.venv[^/]*/",
        "(^|/)frontend/node_modules/",
        "(^|/)frontend/dist/",
        "(^|/)backend/build/",
        "(^|/)backend/dist/",
        "(^|/)backend/[^/]+\.egg-info/",
        "(^|/)__pycache__/",
        "(^|/)\.pytest_cache/"
    )
    foreach ($entry in $entries) {
        foreach ($pattern in $forbiddenPatterns) {
            if ($entry -match $pattern) {
                throw "交付包包含禁止项：$entry"
            }
        }
    }

    Move-Item -LiteralPath $temporaryZip -Destination $OutputPath -Force
    [pscustomobject]@{
        Success = $true
        OutputPath = $OutputPath
        Entries = $entries.Count
        SizeBytes = (Get-Item -LiteralPath $OutputPath).Length
        Sha256 = (Get-FileHash -LiteralPath $OutputPath -Algorithm SHA256).Hash
    } | Format-List
} finally {
    if (Test-Path -LiteralPath $temporaryZip) {
        Remove-Item -LiteralPath $temporaryZip -Force
    }
}
