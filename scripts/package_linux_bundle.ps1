param(
    [string]$OutputPath = ""
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not $OutputPath) {
    $OutputPath = Join-Path (Split-Path -Parent $projectRoot) "科研复现值班号-Linux部署包.tar.gz"
}
$OutputPath = [IO.Path]::GetFullPath($OutputPath)

Push-Location (Join-Path $projectRoot "frontend")
try {
    npm run build
    if ($LASTEXITCODE -ne 0) {
        throw "Frontend build failed."
    }
} finally {
    Pop-Location
}

Push-Location $projectRoot
try {
    & tar.exe -czf $OutputPath `
        --exclude=.git `
        --exclude=.env `
        --exclude=.env.production `
        --exclude=.env.worker `
        --exclude=.venv `
        --exclude=.venv-repro `
        --exclude=.venv312 `
        --exclude=data `
        --exclude=docs/acceptance/rendered `
        --exclude=frontend/node_modules `
        --exclude=backend/build `
        --exclude=backend/dist `
        --exclude=backend/*.egg-info `
        --exclude=__pycache__ `
        --exclude=.pytest_cache `
        --exclude=tools `
        --exclude="*.log" `
        -C $projectRoot .
    if ($LASTEXITCODE -ne 0) {
        throw "Linux bundle creation failed."
    }
} finally {
    Pop-Location
}

[pscustomobject]@{
    OutputPath = $OutputPath
    SizeBytes = (Get-Item -LiteralPath $OutputPath).Length
    Sha256 = (Get-FileHash -LiteralPath $OutputPath -Algorithm SHA256).Hash
} | Format-List
