param(
    [string]$BaseUrl = "https://lnuora-ip-39-172-4-30.tunnelmole.net",
    [string]$SessionCookieFile = "data\e2e-session.txt",
    [int]$TimeoutSeconds = 300
)

$ErrorActionPreference = "Stop"
$baseUrl = $BaseUrl.TrimEnd("/")
if (-not (Test-Path -LiteralPath $SessionCookieFile)) {
    throw "Session cookie file not found: $SessionCookieFile"
}
$cookie = (Get-Content -LiteralPath $SessionCookieFile -Raw).Trim()
if (-not $cookie) {
    throw "Session cookie is empty."
}
$headers = @{ Cookie = $cookie }
$results = [System.Collections.Generic.List[object]]::new()
$nonTerminal = @("DRAFT", "QUEUED", "PREPARING", "RUNNING", "EVALUATING")

function Invoke-Api {
    param(
        [string]$Method = "GET",
        [string]$Path,
        [object]$Body = $null
    )
    $params = @{
        Uri = "$baseUrl$Path"
        Method = $Method
        Headers = $headers
        ContentType = "application/json"
        SkipHttpErrorCheck = $true
        TimeoutSec = 30
    }
    if ($null -ne $Body) {
        $params.Body = $Body | ConvertTo-Json -Depth 30 -Compress
    }
    $response = Invoke-WebRequest @params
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

function Wait-Task {
    param([string]$TaskId, [int]$LimitSeconds)
    $deadline = (Get-Date).AddSeconds($LimitSeconds)
    do {
        Start-Sleep -Seconds 2
        $detail = Invoke-Api -Path "/api/tasks/$TaskId"
        $status = [string]$detail.Data.status
    } while ($status -in $nonTerminal -and (Get-Date) -lt $deadline)
    $detail
}

$health = Invoke-Api -Path "/api/health"
if ($health.StatusCode -ne 200 -or $health.Data.auth_mode -ne "feishu") {
    throw "Expected a healthy Feishu-authenticated service."
}

function ConvertTo-Base64([string]$Text) {
    [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Text))
}

$irisCode = @'
import csv
rows = list(csv.DictReader(open("iris.csv", encoding="utf-8")))
print(f"row_count={len(rows)}")
print(f"species_count={len({row['species'] for row in rows})}")
print(f"sepal_mean={sum(float(row['sepal_length']) for row in rows) / len(rows):.6f}")
'@

$penguinsCode = @'
import csv
rows = list(csv.DictReader(open("penguins.csv", encoding="utf-8")))
columns = ("bill_length_mm", "bill_depth_mm", "flipper_length_mm", "body_mass_g")
complete = [row for row in rows if all(row.get(column) for column in columns)]
print(f"complete_rows={len(complete)}")
print(f"species_count={len({row['species'] for row in complete})}")
print(f"body_mass_mean={sum(float(row['body_mass_g']) for row in complete) / len(complete):.6f}")
'@

$requestsCode = @'
from requests import Request, Session
prepared = Session().prepare_request(Request("GET", "https://example.com/api?x=1"))
print("exit_code=0")
print(f"method_ok={int(prepared.method == 'GET')}")
print(f"url_ok={int('example.com/api' in prepared.url)}")
'@

$clickCode = @'
import click
from click.testing import CliRunner

@click.command()
@click.option("--number", type=int, required=True)
def cli(number):
    click.echo(str(number * number))

result = CliRunner().invoke(cli, ["--number", "7"])
print(f"exit_code={result.exit_code}")
print(f"squared={result.output.strip()}")
'@

$helloCode = @'
from pathlib import Path
text = Path("README").read_text(encoding="utf-8")
print(f"readme_bytes={len(text.encode('utf-8'))}")
print(f"hello_world={int(text.strip() == 'Hello World!')}")
'@

$py = { param($Code) "exec(__import__('base64').b64decode('$(ConvertTo-Base64 $Code)').decode('utf-8'))" }

$cases = @(
    @{
        Name = "Iris 数据分析"
        Repo = "https://github.com/mwaskom/seaborn-data"
        Setup = @()
        Run = @("{python}", "-c", (& $py $irisCode))
        Expected = @{ row_count = 150; species_count = 3; sepal_mean = 5.843333 }
        Tolerance = @{ row_count = 0; species_count = 0; sepal_mean = 0.000001 }
    },
    @{
        Name = "Penguins 数据完整性"
        Repo = "https://github.com/mwaskom/seaborn-data"
        Setup = @()
        Run = @("{python}", "-c", (& $py $penguinsCode))
        Expected = @{ complete_rows = 342; species_count = 3; body_mass_mean = 4201.754386 }
        Tolerance = @{ complete_rows = 0; species_count = 0; body_mass_mean = 0.000001 }
    },
    @{
        Name = "Requests PreparedRequest"
        Repo = "https://github.com/psf/requests"
        Setup = @(, @("{python}", "-m", "pip", "install", "-e", "."))
        Run = @("{python}", "-c", (& $py $requestsCode))
        Expected = @{ exit_code = 0; method_ok = 1; url_ok = 1 }
        Tolerance = @{ exit_code = 0; method_ok = 0; url_ok = 0 }
    },
    @{
        Name = "Click CliRunner"
        Repo = "https://github.com/pallets/click"
        Setup = @(, @("{python}", "-m", "pip", "install", "-e", "."))
        Run = @("{python}", "-c", (& $py $clickCode))
        Expected = @{ exit_code = 0; squared = 49 }
        Tolerance = @{ exit_code = 0; squared = 0 }
    },
    @{
        Name = "Hello-World 仓库读取"
        Repo = "https://github.com/octocat/Hello-World"
        Setup = @()
        Run = @("{python}", "-c", (& $py $helloCode))
        Expected = @{ readme_bytes = 13; hello_world = 1 }
        Tolerance = @{ readme_bytes = 0; hello_world = 0 }
    }
)

$created = foreach ($case in $cases) {
    $suffix = Get-Date -Format "HHmmssfff"
    $payload = @{
        title = "真实项目验收-$($case.Name)-$suffix"
        repo_url = $case.Repo
        expected_metrics = $case.Expected
        metric_tolerances = $case.Tolerance
        setup_commands = $case.Setup
        run_command = $case.Run
        timeout_seconds = 240
    }
    $response = Invoke-Api -Method "POST" -Path "/api/tasks" -Body $payload
    if ($response.StatusCode -ne 201) {
        throw "Task creation failed for $($case.Name): $($response.StatusCode) $($response.Text)"
    }
    $taskId = [string]$response.Data.id
    $confirm = Invoke-Api -Method "POST" -Path "/api/tasks/$taskId/confirm" -Body @{}
    if ($confirm.StatusCode -ne 200) {
        throw "Task confirmation failed for $($case.Name): $($confirm.StatusCode) $($confirm.Text)"
    }
    [pscustomobject]@{ Case = $case.Name; Id = $taskId }
}

$rows = foreach ($item in $created) {
    $detail = Wait-Task -TaskId $item.Id -LimitSeconds $TimeoutSeconds
    $runs = @($detail.Data.runs)
    $latest = if ($runs.Count -gt 0) { $runs[-1] } else { $null }
    $metrics = if ($latest) { @($latest.metrics) } else { @() }
    $evidence = if ($latest) { @($latest.evidence) } else { @() }
    $report = Invoke-Api -Path "/api/tasks/$($item.Id)/report"
    $passed = (
        $detail.Data.status -eq "SUCCEEDED" -and
        $metrics.Count -gt 0 -and
        @($metrics | Where-Object { -not $_.passed }).Count -eq 0 -and
        $evidence.Count -gt 0 -and
        $report.StatusCode -eq 200
    )
    $results.Add([pscustomobject]@{
        Case = $item.Case
        TaskId = $item.Id
        Status = $detail.Data.status
        Metrics = $metrics.Count
        Evidence = $evidence.Count
        Report = $report.StatusCode
        Passed = $passed
    })
}

$results | Format-Table -AutoSize
$failed = @($results | Where-Object { -not $_.Passed })
if ($failed.Count -gt 0) {
    Write-Output "Real-project acceptance failed: $($failed.Count) case(s)."
    exit 1
}
Write-Output "Real-project acceptance passed: $($results.Count) case(s)."
