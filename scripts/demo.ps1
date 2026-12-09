param(
    [ValidateSet("success", "metric-mismatch", "dependency-failure", "timeout")]
    [string]$Fixture = "success"
)

$ErrorActionPreference = "Stop"
$baseUrl = "http://127.0.0.1:8787"

$task = Invoke-RestMethod -Method Post -Uri "$baseUrl/api/tasks" `
    -ContentType "application/json" `
    -Body (@{
        title = "演示任务：$Fixture"
        fixture_key = $Fixture
    } | ConvertTo-Json)

$confirmed = Invoke-RestMethod -Method Post -Uri "$baseUrl/api/tasks/$($task.id)/confirm"
Write-Output "已创建并确认任务：$($confirmed.id)"
Write-Output "打开：$baseUrl/tasks/$($confirmed.id)"
