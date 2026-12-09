$ErrorActionPreference = "Stop"
$frontend = Join-Path (Split-Path -Parent $PSScriptRoot) "frontend"
Push-Location $frontend
try {
    npm run dev
} finally {
    Pop-Location
}
