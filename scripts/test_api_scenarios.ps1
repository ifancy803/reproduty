param(
    [string]$BaseUrl = "http://127.0.0.1:8787",
    [string]$Token = "",
    [string]$TokenFile = "",
    [string]$SessionCookie = "",
    [int]$TimeoutSeconds = 90
)

$ErrorActionPreference = "Stop"
$baseUrl = $BaseUrl.TrimEnd("/")
$results = [System.Collections.Generic.List[object]]::new()
$headers = @{}

if (-not $Token -and $TokenFile) {
    if (-not (Test-Path -LiteralPath $TokenFile)) {
        throw "Token file does not exist: $TokenFile"
    }
    $tokenLine = Get-Content -LiteralPath $TokenFile |
        Where-Object { $_ -match "^REPRODUTY_ACCESS_TOKEN=" } |
        Select-Object -First 1
    if ($tokenLine) {
        $Token = ($tokenLine -split "=", 2)[1].Trim()
    }
}
if ($Token) {
    $headers["X-ReproDuty-Token"] = $Token
}
if ($SessionCookie) {
    $headers["Cookie"] = $SessionCookie
}

function Add-Result {
    param(
        [string]$Case,
        [bool]$Passed,
        [string]$Detail
    )
    $results.Add([pscustomobject]@{
        Case = $Case
        Passed = $Passed
        Detail = $Detail
    })
}

function Invoke-Api {
    param(
        [string]$Method = "GET",
        [string]$Path,
        [object]$Body = $null,
        [hashtable]$ExtraHeaders = @{}
    )

    $requestHeaders = @{}
    foreach ($key in $headers.Keys) {
        $requestHeaders[$key] = $headers[$key]
    }
    foreach ($key in $ExtraHeaders.Keys) {
        if ([string]::IsNullOrEmpty([string]$ExtraHeaders[$key])) {
            $requestHeaders.Remove($key)
        } else {
            $requestHeaders[$key] = $ExtraHeaders[$key]
        }
    }
    $parameters = @{
        Uri = "$baseUrl$Path"
        Method = $Method
        Headers = $requestHeaders
        ContentType = "application/json"
        SkipHttpErrorCheck = $true
        TimeoutSec = 15
    }
    if ($null -ne $Body) {
        $parameters.Body = ($Body | ConvertTo-Json -Depth 10 -Compress)
    }
    $response = Invoke-WebRequest @parameters
    $data = $null
    if ($response.Content) {
        try {
            $data = $response.Content | ConvertFrom-Json
        } catch {
            $data = $null
        }
    }
    return [pscustomobject]@{
        StatusCode = [int]$response.StatusCode
        Data = $data
        Text = [string]$response.Content
    }
}

$health = Invoke-Api -Path "/api/health"
Add-Result "health endpoint" ($health.StatusCode -eq 200 -and $health.Data.ok) (
    "status=$($health.StatusCode),auth=$($health.Data.auth_mode),llm=$($health.Data.llm_mode)"
)

$authMode = [string]$health.Data.auth_mode
if ($authMode -eq "token") {
    $missing = Invoke-Api -Path "/api/tasks" -ExtraHeaders @{ "X-ReproDuty-Token" = "" }
    Add-Result "token auth rejects missing token" ($missing.StatusCode -eq 403) (
        "status=$($missing.StatusCode)"
    )
    $wrong = Invoke-Api -Path "/api/tasks" -ExtraHeaders @{ "X-ReproDuty-Token" = "wrong-token" }
    Add-Result "token auth rejects wrong token" ($wrong.StatusCode -eq 403) (
        "status=$($wrong.StatusCode)"
    )
    if (-not $Token) {
        throw "Token auth is enabled but no token was provided."
    }
    $valid = Invoke-Api -Path "/api/tasks?limit=1"
    Add-Result "token auth accepts valid token" ($valid.StatusCode -eq 200) (
        "status=$($valid.StatusCode)"
    )
} elseif ($authMode -eq "feishu") {
    $missing = Invoke-Api -Path "/api/tasks"
    Add-Result "feishu auth rejects missing session" ($missing.StatusCode -eq 401) (
        "status=$($missing.StatusCode)"
    )
    if ($SessionCookie) {
        $valid = Invoke-Api -Path "/api/tasks?limit=1"
        Add-Result "feishu auth accepts session" ($valid.StatusCode -eq 200) (
            "status=$($valid.StatusCode)"
        )
    }
} else {
    $open = Invoke-Api -Path "/api/tasks?limit=1"
    Add-Result "disabled auth allows access" ($open.StatusCode -eq 200) (
        "status=$($open.StatusCode)"
    )
}

$badTask = Invoke-Api -Method "POST" -Path "/api/tasks" -Body @{
    title = "invalid-task-without-command"
    repo_url = "https://github.com/example/repository"
    expected_metrics = @{ accuracy = 0.9 }
}
Add-Result "rejects an external task without run command" ($badTask.StatusCode -eq 422) (
    "status=$($badTask.StatusCode)"
)

$cases = @(
    @{ Key = "success"; Expected = "SUCCEEDED" },
    @{ Key = "metric-mismatch"; Expected = "FAILED" },
    @{ Key = "dependency-failure"; Expected = "NEEDS_HUMAN" },
    @{ Key = "timeout"; Expected = "NEEDS_HUMAN" },
    @{ Key = "cv-deep-learning"; Expected = "SUCCEEDED" },
    @{ Key = "time-series-forecasting"; Expected = "SUCCEEDED" }
)

$nonTerminal = @("DRAFT", "QUEUED", "PREPARING", "RUNNING", "EVALUATING")
foreach ($case in $cases) {
    $suffix = Get-Date -Format "HHmmssfff"
    $created = Invoke-Api -Method "POST" -Path "/api/tasks" -Body @{
        title = "acceptance-$($case.Key)-$suffix"
        fixture_key = $case.Key
    }
    if ($created.StatusCode -ne 201) {
        Add-Result "fixture $($case.Key)" $false "create status=$($created.StatusCode)"
        continue
    }

    $taskId = [string]$created.Data.id
    $confirmed = Invoke-Api -Method "POST" -Path "/api/tasks/$taskId/confirm" -Body @{
        note = "automated acceptance"
    }
    if ($confirmed.StatusCode -ne 200) {
        Add-Result "fixture $($case.Key)" $false "confirm status=$($confirmed.StatusCode)"
        continue
    }

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        Start-Sleep -Milliseconds 750
        $detail = Invoke-Api -Path "/api/tasks/$taskId"
        $status = [string]$detail.Data.status
    } while ($status -in $nonTerminal -and (Get-Date) -lt $deadline)

    $report = Invoke-Api -Path "/api/tasks/$taskId/report"
    $runs = @($detail.Data.runs)
    $evidence = if ($runs.Count -gt 0) { @($runs[0].evidence) } else { @() }
    $passed = (
        $status -eq $case.Expected -and
        $runs.Count -eq 1 -and
        $evidence.Count -gt 0 -and
        $report.StatusCode -eq 200
    )
    Add-Result "fixture $($case.Key)" $passed (
        "status=$status,expected=$($case.Expected),runs=$($runs.Count)," +
        "evidence=$($evidence.Count),report=$($report.StatusCode)"
    )
}

$results | Format-Table -AutoSize
$failed = @($results | Where-Object { -not $_.Passed })
if ($failed.Count -gt 0) {
    Write-Output "API acceptance failed: $($failed.Count) case(s)."
    exit 1
}
Write-Output "API acceptance passed: $($results.Count) case(s)."
