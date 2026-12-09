$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$source = Join-Path $projectRoot ".env.production.example"
$target = Join-Path $projectRoot ".env.production"

if (-not (Test-Path -LiteralPath $source)) {
    throw "缺少 .env.production.example"
}
if (Test-Path -LiteralPath $target) {
    throw ".env.production 已存在，为避免覆盖配置已停止操作。"
}

$python = Join-Path $projectRoot ".venv312\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python)) {
    throw "未找到 .venv312，请先安装 Python 依赖。"
}
$sessionSecret = & $python -c "import secrets; print(secrets.token_urlsafe(48))"
$content = Get-Content -Raw -LiteralPath $source
$content = $content -replace '(?m)^REPRODUTY_SESSION_SECRET=.*$', "REPRODUTY_SESSION_SECRET=$sessionSecret"
Set-Content -LiteralPath $target -Value $content -Encoding utf8

Write-Output "已创建 $target"
Write-Output "请继续填写 FEISHU_APP_SECRET、内部 HTTPS 地址和 DeepSeek API Key。"
