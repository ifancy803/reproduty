param(
    [string]$BaseUrl = "http://127.0.0.1:8787",
    [string]$Token = "acceptance-token",
    [string]$PublicRepoUrl = "https://github.com/octocat/Hello-World",
    [int]$TimeoutSeconds = 120,
    [switch]$SkipExternalRepository
)

$ErrorActionPreference = "Stop"
$baseUrl = $BaseUrl.TrimEnd("/")
$headers = @{ "X-ReproDuty-Token" = $Token }
$results = [System.Collections.Generic.List[object]]::new()
$nonTerminal = @("DRAFT", "QUEUED", "PREPARING", "RUNNING", "EVALUATING")

function Add-Result {
    param([string]$Case, [bool]$Passed, [string]$Detail)
    $results.Add([pscustomobject]@{ Case = $Case; Passed = $Passed; Detail = $Detail })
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
        TimeoutSec = 30
    }
    if ($null -ne $Body) {
        $parameters.Body = ($Body | ConvertTo-Json -Depth 20 -Compress)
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
    [pscustomobject]@{
        StatusCode = [int]$response.StatusCode
        Data = $data
        Text = [string]$response.Content
    }
}

function New-And-Confirm {
    param([hashtable]$Body)
    $created = Invoke-Api -Method "POST" -Path "/api/tasks" -Body $Body
    if ($created.StatusCode -ne 201) {
        throw "Task creation failed with $($created.StatusCode): $($created.Text)"
    }
    $id = [string]$created.Data.id
    $confirmed = Invoke-Api -Method "POST" -Path "/api/tasks/$id/confirm" -Body @{}
    if ($confirmed.StatusCode -ne 200) {
        throw "Task confirmation failed with $($confirmed.StatusCode): $($confirmed.Text)"
    }
    $id
}

function Wait-Task {
    param([string]$TaskId)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        Start-Sleep -Milliseconds 600
        $detail = Invoke-Api -Path "/api/tasks/$TaskId"
        $status = [string]$detail.Data.status
    } while ($status -in $nonTerminal -and (Get-Date) -lt $deadline)
    $detail
}

function Test-Rejected {
    param([string]$Case, [hashtable]$Body, [int]$ExpectedStatus = 422)
    $response = Invoke-Api -Method "POST" -Path "/api/tasks" -Body $Body
    Add-Result $Case ($response.StatusCode -eq $ExpectedStatus) (
        "status=$($response.StatusCode), expected=$ExpectedStatus"
    )
}

$health = Invoke-Api -Path "/api/health"
Add-Result "health" ($health.StatusCode -eq 200 -and $health.Data.ok) (
    "status=$($health.StatusCode),auth=$($health.Data.auth_mode)"
)

$missing = Invoke-Api -Path "/api/tasks" -ExtraHeaders @{ "X-ReproDuty-Token" = "" }
$wrong = Invoke-Api -Path "/api/tasks" -ExtraHeaders @{ "X-ReproDuty-Token" = "wrong-token" }
Add-Result "token guard" ($missing.StatusCode -eq 403 -and $wrong.StatusCode -eq 403) (
    "missing=$($missing.StatusCode),wrong=$($wrong.StatusCode)"
)

$ui = Invoke-WebRequest -Uri $baseUrl -TimeoutSec 15 -SkipHttpErrorCheck
Add-Result "web workbench" ($ui.StatusCode -eq 200 -and $ui.Content -match 'id="root"') (
    "status=$($ui.StatusCode),bytes=$($ui.RawContentLength)"
)

$fixtureList = Invoke-Api -Path "/api/fixtures"
$fixtureKeys = @($fixtureList.Data | ForEach-Object { $_.key })
Add-Result "fixture catalog" (
    $fixtureKeys -contains "cv-deep-learning" -and
    $fixtureKeys -contains "time-series-forecasting"
) ("fixtures=$($fixtureKeys -join ',')")

Test-Rejected "reject HTTP repository" @{
    title = "reject-http"
    repo_url = "http://github.com/octocat/Hello-World"
    expected_metrics = @{ accuracy = 0.9 }
    metric_tolerances = @{ accuracy = 0.1 }
    run_command = @("{python}", "main.py")
}
Test-Rejected "reject URL credentials" @{
    title = "reject-credentials"
    repo_url = "https://user:secret@github.com/octocat/Hello-World"
    expected_metrics = @{ accuracy = 0.9 }
    metric_tolerances = @{ accuracy = 0.1 }
    run_command = @("{python}", "main.py")
}
Test-Rejected "reject negative tolerance" @{
    title = "reject-negative"
    repo_url = $PublicRepoUrl
    expected_metrics = @{ accuracy = 0.9 }
    metric_tolerances = @{ accuracy = -0.01 }
    run_command = @("{python}", "main.py")
}
Test-Rejected "reject missing tolerance" @{
    title = "reject-missing-tolerance"
    repo_url = $PublicRepoUrl
    expected_metrics = @{ accuracy = 0.9 }
    run_command = @("{python}", "main.py")
}
Test-Rejected "reject extra tolerance" @{
    title = "reject-extra-tolerance"
    repo_url = $PublicRepoUrl
    expected_metrics = @{ accuracy = 0.9 }
    metric_tolerances = @{ accuracy = 0.01; loss = 0.1 }
    run_command = @("{python}", "main.py")
}
Test-Rejected "reject blank metric name" @{
    title = "reject-blank-metric"
    repo_url = $PublicRepoUrl
    expected_metrics = @{ " " = 0.9 }
    metric_tolerances = @{ " " = 0.1 }
    run_command = @("{python}", "main.py")
}
Test-Rejected "reject command whitespace" @{
    title = "reject-command-whitespace"
    repo_url = $PublicRepoUrl
    expected_metrics = @{ accuracy = 0.9 }
    metric_tolerances = @{ accuracy = 0.01 }
    run_command = @("{python}", " ")
}

$multiId = New-And-Confirm @{
    title = "container-multi-domain-time-series"
    fixture_key = "time-series-forecasting"
}
$multi = Wait-Task $multiId
$multiLatest = @($multi.Data.runs)[-1]
$multiReport = Invoke-Api -Path "/api/tasks/$multiId/report"
Add-Result "multi-domain time series" (
    $multi.Data.status -eq "SUCCEEDED" -and
    @($multiLatest.metrics).Count -eq 2 -and
    @($multiLatest.metrics | Where-Object { -not $_.passed }).Count -eq 0 -and
    $multiReport.Text -match "mae" -and
    $multiReport.Text -match "rmse"
) (
    "status=$($multi.Data.status),metrics=$(@($multiLatest.metrics).Count),report=$($multiReport.StatusCode)"
)

$blockedId = New-And-Confirm @{
    title = "container-disallowed-executable"
    fixture_key = "success"
    run_command = @("bash", "-c", "echo blocked")
}
$blocked = Wait-Task $blockedId
$blockedLatest = @($blocked.Data.runs)[-1]
Add-Result "disallowed executable is contained" (
    $blocked.Data.status -eq "NEEDS_HUMAN" -and
    @($blockedLatest.evidence | Where-Object { $_.kind -eq "RUNNER_ERROR" }).Count -gt 0
) "status=$($blocked.Data.status)"

$setupOkId = New-And-Confirm @{
    title = "container-setup-command-success"
    fixture_key = "success"
    setup_commands = @(, @("{python}", "-c", "print('setup ok')"))
}
$setupOk = Wait-Task $setupOkId
Add-Result "setup command success" (
    $setupOk.Data.status -eq "SUCCEEDED" -and
    @($setupOk.Data.runs)[-1].evidence.Count -gt 0
) "status=$($setupOk.Data.status)"

$setupFailId = New-And-Confirm @{
    title = "container-setup-command-failure"
    fixture_key = "success"
    setup_commands = @(, @("{python}", "-c", "raise SystemExit('setup failed')"))
}
$setupFail = Wait-Task $setupFailId
$setupFailLatest = @($setupFail.Data.runs)[-1]
Add-Result "setup failure escalates" (
    $setupFail.Data.status -eq "NEEDS_HUMAN" -and
    @($setupFailLatest.evidence | Where-Object { $_.kind -eq "SETUP_LOG" }).Count -gt 0
) "status=$($setupFail.Data.status)"

if (-not $SkipExternalRepository) {
    $externalBody = @{
        title = "container-public-repository"
        repo_url = $PublicRepoUrl
        expected_metrics = @{ accuracy = 0.97; loss = 0.245 }
        metric_tolerances = @{ accuracy = 0.001; loss = 0.002 }
        run_command = @(
            "{python}", "-c",
            "print('accuracy=9.7e-1'); print('loss=0.2450')"
        )
        timeout_seconds = 90
    }
    $externalId = New-And-Confirm $externalBody
    $external = Wait-Task $externalId
    $externalLatest = @($external.Data.runs)[-1]
    $externalReport = Invoke-Api -Path "/api/tasks/$externalId/report"
    Add-Result "public repository and scientific notation" (
        $external.Data.status -eq "SUCCEEDED" -and
        @($externalLatest.metrics).Count -eq 2 -and
        @($externalLatest.metrics | Where-Object { -not $_.passed }).Count -eq 0 -and
        $externalReport.StatusCode -eq 200
    ) (
        "status=$($external.Data.status),metrics=$(@($externalLatest.metrics).Count),report=$($externalReport.StatusCode)"
    )

    $missingMetricId = New-And-Confirm @{
        title = "container-missing-observed-metric"
        repo_url = $PublicRepoUrl
        expected_metrics = @{ accuracy = 0.97; loss = 0.245 }
        metric_tolerances = @{ accuracy = 0.001; loss = 0.002 }
        run_command = @("{python}", "-c", "print('accuracy=0.9700')")
        timeout_seconds = 90
    }
    $missingMetric = Wait-Task $missingMetricId
    $missingMetricLatest = @($missingMetric.Data.runs)[-1]
    Add-Result "missing observed metric fails" (
        $missingMetric.Data.status -eq "FAILED" -and
        @($missingMetricLatest.metrics | Where-Object {
            $_.name -eq "loss" -and $null -eq $_.observed_value -and $_.passed -eq 0
        }).Count -eq 1
    ) "status=$($missingMetric.Data.status)"

    $mismatchId = New-And-Confirm @{
        title = "container-metric-outside-tolerance"
        repo_url = $PublicRepoUrl
        expected_metrics = @{ accuracy = 0.99 }
        metric_tolerances = @{ accuracy = 0.001 }
        run_command = @("{python}", "-c", "print('accuracy=0.9700')")
        timeout_seconds = 90
    }
    $mismatch = Wait-Task $mismatchId
    Add-Result "metric outside tolerance fails" (
        $mismatch.Data.status -eq "FAILED" -and
        @($mismatch.Data.runs)[-1].metrics[0].passed -eq 0
    ) "status=$($mismatch.Data.status)"

    $untrustedId = New-And-Confirm @{
        title = "container-untrusted-git-host"
        repo_url = "https://example.com/not-a-trusted-repository"
        expected_metrics = @{ accuracy = 0.9 }
        metric_tolerances = @{ accuracy = 0.1 }
        run_command = @("{python}", "main.py")
        timeout_seconds = 30
    }
    $untrusted = Wait-Task $untrustedId
    Add-Result "untrusted Git host is blocked" (
        $untrusted.Data.status -eq "NEEDS_HUMAN" -and
        @(@($untrusted.Data.runs)[-1].evidence |
            Where-Object { $_.kind -eq "RUNNER_ERROR" }).Count -gt 0
    ) "status=$($untrusted.Data.status)"
}

$parallelIds = @()
1..5 | ForEach-Object {
    $parallelIds += New-And-Confirm @{
        title = "container-concurrent-$_"
        fixture_key = "success"
    }
}
$parallelDetails = @($parallelIds | ForEach-Object { Wait-Task $_ })
Add-Result "five queued tasks" (
    @($parallelDetails | Where-Object { $_.Data.status -eq "SUCCEEDED" }).Count -eq 5
) ("statuses=$((@($parallelDetails | ForEach-Object { $_.Data.status })) -join ',')")

$retryId = New-And-Confirm @{
    title = "container-retry"
    fixture_key = "metric-mismatch"
}
$firstRetry = Wait-Task $retryId
$retryResponse = Invoke-Api -Method "POST" -Path "/api/tasks/$retryId/retry" -Body @{
    note = "container acceptance retry"
}
$secondRetry = Wait-Task $retryId
Add-Result "failed task can be retried" (
    $firstRetry.Data.status -eq "FAILED" -and
    $retryResponse.StatusCode -eq 200 -and
    $secondRetry.Data.status -eq "FAILED" -and
    @($secondRetry.Data.runs).Count -eq 2
) "first=$($firstRetry.Data.status),retry=$($retryResponse.StatusCode),runs=$(@($secondRetry.Data.runs).Count)"

$humanId = New-And-Confirm @{
    title = "container-manual-escalation"
    fixture_key = "dependency-failure"
}
$human = Wait-Task $humanId
$escalated = Invoke-Api -Method "POST" -Path "/api/tasks/$humanId/escalate" -Body @{
    note = "assign to domain expert"
}
$humanAfter = Invoke-Api -Path "/api/tasks/$humanId"
Add-Result "manual escalation" (
    $human.Data.status -eq "NEEDS_HUMAN" -and
    $escalated.StatusCode -eq 200 -and
    @($humanAfter.Data.escalations).Count -eq 1
) "status=$($human.Data.status),escalations=$(@($humanAfter.Data.escalations).Count)"

$cancel = Invoke-Api -Method "POST" -Path "/api/tasks" -Body @{
    title = "container-cancel-before-run"
    fixture_key = "timeout"
}
$cancelId = [string]$cancel.Data.id
$cancelled = Invoke-Api -Method "POST" -Path "/api/tasks/$cancelId/cancel" -Body @{
    note = "cancel from acceptance"
}
$illegalConfirm = Invoke-Api -Method "POST" -Path "/api/tasks/$cancelId/confirm" -Body @{}
Add-Result "cancel and state boundary" (
    $cancelled.StatusCode -eq 200 -and
    $cancelled.Data.status -eq "CANCELLED" -and
    $illegalConfirm.StatusCode -eq 409
) "cancel=$($cancelled.StatusCode),confirm=$($illegalConfirm.StatusCode)"

$succeededId = [string]$multi.Data.id
$illegalEscalate = Invoke-Api -Method "POST" -Path "/api/tasks/$succeededId/escalate" -Body @{
    note = "illegal escalation check"
}
Add-Result "illegal transition rejected" (
    $illegalEscalate.StatusCode -eq 409
) "status=$($illegalEscalate.StatusCode)"

$results | Format-Table -AutoSize
$failed = @($results | Where-Object { -not $_.Passed })
if ($failed.Count -gt 0) {
    Write-Output "Container acceptance failed: $($failed.Count) case(s)."
    exit 1
}
Write-Output "Container acceptance passed: $($results.Count) case(s)."
