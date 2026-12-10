$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $root ".env.worker"
if (-not (Test-Path -LiteralPath $envPath)) {
    throw "缺少部署端 Worker 配置：$envPath"
}

foreach ($line in [IO.File]::ReadAllLines($envPath)) {
    if ($line -match '^\s*#' -or $line -notmatch '^([^=]+)=(.*)$') {
        continue
    }
    Set-Item -Path "Env:$($matches[1].Trim())" -Value $matches[2].Trim()
}

$pythonCandidates = @(
    (Join-Path $root ".venv\Scripts\python.exe"),
    (Join-Path $root ".venv312\Scripts\python.exe"),
    (Join-Path $root ".venv-repro\Scripts\python.exe")
)
$python = $pythonCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $python) {
    throw "缺少 Worker Python 环境。请先运行：py -3.12 -m venv .venv; .\.venv\Scripts\python.exe -m pip install .\backend"
}

Set-Location $root
& $python "scripts\remote_worker.py"

