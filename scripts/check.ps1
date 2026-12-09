$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot ".venv312\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    throw "未找到 .venv312。"
}

Push-Location $projectRoot
try {
    & $python -m pytest -q backend\tests
    Push-Location frontend
    try {
        npm run build
    } finally {
        Pop-Location
    }
} finally {
    Pop-Location
}
