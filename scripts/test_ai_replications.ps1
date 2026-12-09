param(
    [string]$BaseUrl = "https://lnuora-ip-39-172-4-30.tunnelmole.net",
    [string]$SessionCookieFile = "data\e2e-session.txt",
    [int]$TimeoutSeconds = 1200,
    [ValidateSet("all", "digital", "cv")]
    [string]$Suite = "all"
)

$ErrorActionPreference = "Stop"
$baseUrl = $BaseUrl.TrimEnd("/")
$cookie = (Get-Content -LiteralPath $SessionCookieFile -Raw).Trim()
if (-not $cookie) {
    throw "Session cookie is empty."
}
$headers = @{ Cookie = $cookie }
$nonTerminal = @("DRAFT", "QUEUED", "PREPARING", "RUNNING", "EVALUATING")

function Invoke-Api {
    param([string]$Method = "GET", [string]$Path, [object]$Body = $null)
    $params = @{
        Uri = "$baseUrl$Path"
        Method = $Method
        Headers = $headers
        ContentType = "application/json"
        SkipHttpErrorCheck = $true
        TimeoutSec = 30
    }
    if ($null -ne $Body) {
        $params.Body = $Body | ConvertTo-Json -Depth 40 -Compress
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

function ConvertTo-Base64([string]$Text) {
    [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Text))
}

$digitalTwinCode = @'
import time
from scripts.run_pinn_heat import run_pinn_heat

started = time.perf_counter()
summary = run_pinn_heat(
    seed=42,
    n_ic=25,
    n_bc=25,
    n_data=0,
    n_f=2048,
    adam_steps=20000,
    lbfgs_max_iter=1000,
)
elapsed = time.perf_counter() - started
pinn_l2 = float(summary["relative_l2_pinn"])
data_l2 = float(summary["relative_l2_data_only"])
ratio = data_l2 / pinn_l2 if pinn_l2 else float("inf")
print(f"pinn_relative_l2={pinn_l2:.10g}")
print(f"data_only_relative_l2={data_l2:.10g}")
print(f"physics_gain_ratio={ratio:.4f}")
print(f"training_seconds={elapsed:.3f}")
print(f"pinn_quality={int(pinn_l2 < 0.05)}")
print(f"physics_gain={int(ratio > 2.0)}")
print(f"training_minutes_ok={int(elapsed >= 120.0)}")
'@

$cvCode = @'
import re
import subprocess
import sys
import time

started = time.perf_counter()
process = subprocess.run(
    [
        sys.executable,
        "mnist/main.py",
        "--epochs", "20",
        "--batch-size", "64",
        "--test-batch-size", "1000",
        "--log-interval", "200",
        "--no-accel",
        "--save-model",
    ],
    text=True,
    capture_output=True,
)
elapsed = time.perf_counter() - started
print(process.stdout)
print(process.stderr, file=sys.stderr)
matches = re.findall(
    r"Test set: Average loss: ([0-9.]+), Accuracy: (\d+)/(\d+) \((\d+)%\)",
    process.stdout,
)
if not matches:
    print("training_seconds=" + f"{elapsed:.3f}")
    print("accuracy_ok=0")
    print("training_minutes_ok=" + str(int(elapsed >= 120.0)))
    raise SystemExit(process.returncode or 2)
loss, correct, total, percent = matches[-1]
accuracy = int(correct) / int(total)
print(f"accuracy={accuracy:.6f}")
print(f"test_loss={float(loss):.6f}")
print(f"training_seconds={elapsed:.3f}")
print(f"accuracy_ok={int(accuracy >= 0.97)}")
print(f"training_minutes_ok={int(elapsed >= 120.0)}")
raise SystemExit(process.returncode)
'@

$tasks = @(
    @{
        Name = "AI-数字孪生-PINN热传导"
        Repo = "https://github.com/mehmetertac/wind-digital-twin"
        Setup = @(
            , @(
                "{python}", "-m", "pip", "install",
                "filelock", "typing-extensions", "sympy", "networkx", "jinja2", "fsspec"
            )
            , @(
                "{python}", "-m", "pip", "install", "torch==2.15.0+cpu",
                "--no-deps", "--index-url", "https://download.pytorch.org/whl/cpu"
            )
            , @("{python}", "-m", "pip", "install", "-e", ".")
        )
        Run = @(
            "{python}", "-c",
            "exec(__import__('base64').b64decode('$(ConvertTo-Base64 $digitalTwinCode)').decode('utf-8'))"
        )
        Expected = @{ pinn_quality = 1; physics_gain = 1; training_minutes_ok = 1 }
        Tolerance = @{ pinn_quality = 0; physics_gain = 0; training_minutes_ok = 0 }
    },
    @{
        Name = "AI-CV-MNIST卷积训练"
        Repo = "https://github.com/pytorch/examples"
        Setup = @(
            , @(
                "{python}", "-m", "pip", "install",
                "filelock", "typing-extensions", "sympy", "networkx", "jinja2",
                "fsspec", "pillow", "numpy"
            )
            , @(
                "{python}", "-m", "pip", "install",
                "torch==2.15.0+cpu", "torchvision==0.29.2+cpu",
                "--no-deps", "--index-url", "https://download.pytorch.org/whl/cpu"
            )
        )
        Run = @(
            "{python}", "-c",
            "exec(__import__('base64').b64decode('$(ConvertTo-Base64 $cvCode)').decode('utf-8'))"
        )
        Expected = @{ accuracy_ok = 1; training_minutes_ok = 1 }
        Tolerance = @{ accuracy_ok = 0; training_minutes_ok = 0 }
    }
)

$selectedTasks = switch ($Suite) {
    "digital" { @($tasks[0]) }
    "cv" { @($tasks[1]) }
    default { $tasks }
}

$created = foreach ($task in $selectedTasks) {
    $response = Invoke-Api -Method "POST" -Path "/api/tasks" -Body @{
        title = $task.Name
        repo_url = $task.Repo
        setup_commands = $task.Setup
        run_command = $task.Run
        expected_metrics = $task.Expected
        metric_tolerances = $task.Tolerance
        timeout_seconds = 900
    }
    if ($response.StatusCode -ne 201) {
        throw "Create failed for $($task.Name): $($response.StatusCode) $($response.Text)"
    }
    $id = [string]$response.Data.id
    $confirmed = Invoke-Api -Method "POST" -Path "/api/tasks/$id/confirm" -Body @{}
    if ($confirmed.StatusCode -ne 200) {
        throw "Confirm failed for $($task.Name): $($confirmed.StatusCode)"
    }
    [pscustomobject]@{ Name = $task.Name; Id = $id }
}

$deadline = (Get-Date).AddSeconds($TimeoutSeconds)
do {
    Start-Sleep -Seconds 5
    $states = foreach ($item in $created) {
        $detail = Invoke-Api -Path "/api/tasks/$($item.Id)"
        [pscustomobject]@{
            Name = $item.Name
            Id = $item.Id
            Status = $detail.Data.status
            Detail = $detail.Data.status_detail
        }
    }
    $states | Format-Table -AutoSize
    $running = @($states | Where-Object Status -in $nonTerminal)
} while ($running.Count -gt 0 -and (Get-Date) -lt $deadline)

$results = foreach ($item in $created) {
    $detail = Invoke-Api -Path "/api/tasks/$($item.Id)"
    $latest = @($detail.Data.runs)[-1]
    $report = Invoke-Api -Path "/api/tasks/$($item.Id)/report"
    $metrics = @($latest.metrics)
    $passed = (
        $detail.Data.status -eq "SUCCEEDED" -and
        $metrics.Count -gt 0 -and
        @($metrics | Where-Object { -not $_.passed }).Count -eq 0 -and
        $report.StatusCode -eq 200
    )
    [pscustomobject]@{
        Name = $item.Name
        Id = $item.Id
        Status = $detail.Data.status
        Commit = $detail.Data.commit_sha
        Duration = $latest.duration_seconds
        Metrics = ($metrics | ForEach-Object { "$($_.name)=$($_.observed_value)" }) -join "; "
        Evidence = @($latest.evidence).Count
        Report = $report.StatusCode
        Passed = $passed
    }
}

$results | Format-List
if (@($results | Where-Object { -not $_.Passed }).Count -gt 0) {
    throw "One or more AI replication tasks failed."
}
Write-Output "AI replication acceptance passed: 2/2."
