$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot ".venv312\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    $python = Join-Path $projectRoot ".venv\Scripts\python.exe"
}
if (-not (Test-Path -LiteralPath $python)) {
    throw "未找到 Python 虚拟环境。请使用 Python 3.11+ 创建 .venv312 并安装 backend[dev]。"
}

Push-Location (Join-Path $projectRoot "backend")
try {
    $env:PYTHONPATH = (Get-Location).Path
    & $python -m app
} finally {
    Pop-Location
}
