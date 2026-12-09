param(
    [switch]$SkipFrontendBuild
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot ".venv312\Scripts\python.exe"
$results = [System.Collections.Generic.List[object]]::new()
. (Join-Path $PSScriptRoot "docker_path.ps1")

function Add-Result {
    param(
        [string]$Name,
        [string]$Status,
        [string]$Detail
    )
    $results.Add([pscustomobject]@{
        Check = $Name
        Status = $Status
        Detail = $Detail
    })
}

Push-Location $projectRoot
try {
    if (Test-Path -LiteralPath $python) {
        Add-Result "Python environment" "PASS" (& $python --version)
    } else {
        Add-Result "Python environment" "FAIL" ".venv312 不存在"
    }

    if (Test-Path -LiteralPath $python) {
        & $python -m pytest -q backend\tests
        if ($LASTEXITCODE -eq 0) {
            Add-Result "Backend tests" "PASS" "pytest passed"
        } else {
            Add-Result "Backend tests" "FAIL" "pytest failed"
        }
    }

    if (-not $SkipFrontendBuild) {
        Push-Location frontend
        try {
            npm run build
            if ($LASTEXITCODE -eq 0) {
                Add-Result "Frontend build" "PASS" "Vite production build passed"
            } else {
                Add-Result "Frontend build" "FAIL" "Vite production build failed"
            }
        } finally {
            Pop-Location
        }
    }

    if (Test-Path -LiteralPath $python) {
        @'
import yaml
from pathlib import Path
for name in ("docker-compose.yml", "docker-compose.tls.yml"):
    yaml.safe_load(Path(name).read_text(encoding="utf-8"))
print("compose-ok")
'@ | & $python -
        if ($LASTEXITCODE -eq 0) {
            Add-Result "Docker Compose syntax" "PASS" "Both YAML files parsed"
        } else {
            Add-Result "Docker Compose syntax" "FAIL" "Compose YAML parse failed"
        }
    }

    $docker = Resolve-ReproDutyDocker -AllowMissing
    if (-not $docker) {
        Add-Result "Docker runtime" "BLOCKED" "Docker CLI is not installed"
    } else {
        & $docker info *> $null
        if ($LASTEXITCODE -eq 0) {
            Add-Result "Docker runtime" "PASS" "Docker daemon is available ($docker)"
        } else {
            Add-Result "Docker runtime" "BLOCKED" "Docker CLI found, but the daemon is not running ($docker)"
        }
    }

    $compose = Resolve-ReproDutyCompose -AllowMissing
    if (-not $compose) {
        Add-Result "Docker Compose runtime" "BLOCKED" "Docker Compose is not installed"
    } else {
        & $compose version *> $null
        if ($LASTEXITCODE -eq 0) {
            Add-Result "Docker Compose runtime" "PASS" (& $compose version)
        } else {
            Add-Result "Docker Compose runtime" "FAIL" "Docker Compose executable failed"
        }

        & $compose -p reproduty --env-file .env.production `
            -f docker-compose.yml -f docker-compose.tls.yml config --quiet
        if ($LASTEXITCODE -eq 0) {
            Add-Result "Docker Compose configuration" "PASS" "Production overlay resolves"
        } else {
            Add-Result "Docker Compose configuration" "FAIL" "Production overlay did not resolve"
        }
    }

    $prodEnv = Join-Path $projectRoot ".env.production"
    if (Test-Path -LiteralPath $prodEnv) {
        $content = Get-Content -Raw -LiteralPath $prodEnv
        $missing = @()
        foreach ($key in @("FEISHU_APP_SECRET", "FEISHU_REDIRECT_URI", "REPRODUTY_PUBLIC_BASE_URL", "REPRODUTY_SESSION_SECRET", "DEEPSEEK_API_KEY")) {
            $match = [regex]::Match($content, "(?m)^$key=(.*)$")
            if (-not $match.Success -or [string]::IsNullOrWhiteSpace($match.Groups[1].Value)) {
                $missing += $key
            }
        }
        if ($missing.Count -eq 0) {
            Add-Result "Production configuration" "PASS" "Required values are present"
        } else {
            Add-Result "Production configuration" "BLOCKED" ("Missing or empty: " + ($missing -join ", "))
        }
    } else {
        Add-Result "Production configuration" "BLOCKED" ".env.production does not exist"
    }

    $results | Format-Table -AutoSize
    $blocked = @($results | Where-Object Status -in @("FAIL", "BLOCKED"))
    if ($blocked.Count -gt 0) {
        Write-Output "`nDelivery self-check is not complete: $($blocked.Count) blocked/failed check(s)."
        exit 2
    }
    Write-Output "`nDelivery self-check passed."
} finally {
    Pop-Location
}
