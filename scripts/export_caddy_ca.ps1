$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$destination = Join-Path $projectRoot "deploy\caddy-root.crt"

Push-Location $projectRoot
try {
    docker compose -f docker-compose.yml -f docker-compose.tls.yml `
        cp reproduty-caddy:/data/caddy/pki/authorities/local/root.crt $destination
    Write-Output "已导出内部根证书：$destination"
    Write-Output "请将此证书安装到访问设备的“受信任的根证书颁发机构”。"
} finally {
    Pop-Location
}
