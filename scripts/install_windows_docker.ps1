param(
    [string]$InstallRoot = "F:\Docker",
    [switch]$SkipWslInstall
)

$ErrorActionPreference = "Stop"

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = [Security.Principal.WindowsPrincipal]::new($identity)
$isAdmin = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    $arguments = @(
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        "`"$PSCommandPath`"",
        "-InstallRoot",
        "`"$InstallRoot`""
    )
    if ($SkipWslInstall) {
        $arguments += "-SkipWslInstall"
    }
    $process = Start-Process `
        -FilePath "powershell.exe" `
        -ArgumentList $arguments `
        -Verb RunAs `
        -WindowStyle Hidden `
        -Wait `
        -PassThru
    exit $process.ExitCode
}

$installDir = Join-Path $InstallRoot "DockerDesktop"
$installerDir = Join-Path $InstallRoot "Installer"
$dataRoot = Join-Path $InstallRoot "Data"
$wslDataRoot = Join-Path $dataRoot "WSL"
$logDir = Join-Path $InstallRoot "Logs"
$installerPath = Join-Path $installerDir "DockerDesktopInstaller.exe"
$transcriptPath = Join-Path $logDir ("install-{0}.log" -f (Get-Date -Format "yyyyMMdd-HHmmss"))

# Docker Desktop 4.101.0, published 2026-11-28. Keep these values pinned so an
# unattended lab installation is reproducible.
$installerUrl = "https://desktop.docker.com/win/main/amd64/247714/Docker%20Desktop%20Installer.exe"
$expectedSha256 = "A0B3689ECAB384BD17DB0D34C1AE4C9FF84E3923A309473D42E1D4C7B930A492"

foreach ($directory in @($installDir, $installerDir, $dataRoot, $wslDataRoot, $logDir)) {
    New-Item -ItemType Directory -Force -Path $directory | Out-Null
}

Start-Transcript -Path $transcriptPath -Force | Out-Null

$rebootRequired = $false

function Invoke-CheckedCommand {
    param(
        [Parameter(Mandatory = $true)]
        [string]$FilePath,
        [Parameter(Mandatory = $false)]
        [string[]]$Arguments = @(),
        [Parameter(Mandatory = $true)]
        [string]$Description,
        [int[]]$AllowedExitCodes = @(0)
    )

    Write-Output "== $Description =="
    & $FilePath @Arguments 2>&1 | ForEach-Object { Write-Output $_ }
    $exitCode = $LASTEXITCODE
    Write-Output "Exit code: $exitCode"
    if ($exitCode -notin $AllowedExitCodes) {
        throw "$Description failed with exit code $exitCode."
    }
    return $exitCode
}

function Test-ComponentRebootPending {
    $locations = @(
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending",
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootInProgress",
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired"
    )
    foreach ($location in $locations) {
        if (Test-Path -LiteralPath $location) {
            return $true
        }
    }
    return $false
}

try {
    Write-Output "Install root: $InstallRoot"
    Write-Output "Docker Desktop directory: $installDir"
    Write-Output "WSL/data directory: $wslDataRoot"

    if (-not $SkipWslInstall) {
        Write-Output "== Enabling Windows virtualization prerequisites =="
        $featureNames = @(
            "Microsoft-Windows-Subsystem-Linux",
            "VirtualMachinePlatform"
        )

        foreach ($featureName in $featureNames) {
            $state = (Get-WindowsOptionalFeature -Online -FeatureName $featureName).State
            Write-Output "$featureName initial state: $state"
            if ($state -ne "Enabled") {
                $dismOutput = & dism.exe /Online /Enable-Feature "/FeatureName:${featureName}" /All /NoRestart 2>&1
                $dismExitCode = $LASTEXITCODE
                $dismOutput | ForEach-Object { Write-Output $_ }
                Write-Output "DISM exit code for ${featureName}: $dismExitCode"
                if ($dismExitCode -notin @(0, 3010)) {
                    throw "Failed to enable $featureName (DISM exit code $dismExitCode)."
                }
                if ($dismExitCode -eq 3010) {
                    $rebootRequired = $true
                }
                $state = (Get-WindowsOptionalFeature -Online -FeatureName $featureName).State
                Write-Output "$featureName resulting state: $state"
            }
        }

        $wslInstallExitCode = Invoke-CheckedCommand `
            -FilePath "wsl.exe" `
            -Arguments @("--install", "--no-distribution") `
            -Description "Installing/updating the WSL 2 platform" `
            -AllowedExitCodes @(0, 3010)

        if ($wslInstallExitCode -eq 3010) {
            $rebootRequired = $true
        }

        try {
            $updateExitCode = Invoke-CheckedCommand `
                -FilePath "wsl.exe" `
                -Arguments @("--update", "--web-download") `
                -Description "Updating WSL 2" `
                -AllowedExitCodes @(0, 3010)
            if ($updateExitCode -eq 3010) {
                $rebootRequired = $true
            }
        } catch {
            Write-Warning "WSL update did not complete now: $($_.Exception.Message)"
        }
    }

    $featureStates = @{}
    foreach ($featureName in @("Microsoft-Windows-Subsystem-Linux", "VirtualMachinePlatform")) {
        $featureStates[$featureName] = [string](
            Get-WindowsOptionalFeature -Online -FeatureName $featureName
        ).State
        Write-Output "$featureName state before Docker install: $($featureStates[$featureName])"
    }

    $wslReady = $false
    try {
        & wsl.exe --version *> $null
        $wslReady = $LASTEXITCODE -eq 0
    } catch {
        $wslReady = $false
    }
    Write-Output "WSL command ready: $wslReady"

    if (
        $featureStates.Values -contains "Disabled" -or
        $featureStates.Values -contains "EnablePending" -or
        -not $wslReady -or
        (Test-ComponentRebootPending)
    ) {
        $rebootRequired = $true
        Write-Output "Windows components are not ready for Docker Desktop. Restart Windows and run this script again."
        [pscustomobject]@{
            Success = $true
            DockerInstalled = $false
            RebootRequired = $true
            FeatureStates = $featureStates
            WslReady = $wslReady
            LogPath = $transcriptPath
        } | ConvertTo-Json -Compress | Set-Content -LiteralPath (Join-Path $logDir "install-result.json") -Encoding UTF8
        exit 3010
    }

    if (-not (Test-Path -LiteralPath $installerPath)) {
        Write-Output "== Downloading Docker Desktop installer =="
        Invoke-WebRequest -Uri $installerUrl -OutFile $installerPath -UseBasicParsing
    } else {
        Write-Output "Using cached Docker Desktop installer: $installerPath"
    }

    $actualSha256 = (Get-FileHash -LiteralPath $installerPath -Algorithm SHA256).Hash.ToUpperInvariant()
    Write-Output "Installer SHA256: $actualSha256"
    if ($actualSha256 -ne $expectedSha256) {
        throw "Installer checksum mismatch. Expected $expectedSha256 but got $actualSha256."
    }

    $signature = Get-AuthenticodeSignature -LiteralPath $installerPath
    Write-Output "Installer signature status: $($signature.Status)"
    Write-Output "Installer signer: $($signature.SignerCertificate.Subject)"
    if ($signature.Status -ne "Valid") {
        throw "Docker Desktop installer has an invalid Authenticode signature."
    }

    Write-Output "== Installing Docker Desktop to $installDir =="
    $installerArguments = @(
        "install",
        "--quiet",
        "--accept-license",
        "--backend=wsl-2",
        "--no-windows-containers",
        "--installation-dir=$installDir",
        "--wsl-default-data-root=$wslDataRoot"
    )
    $installerProcess = Start-Process `
        -FilePath $installerPath `
        -ArgumentList $installerArguments `
        -Wait `
        -PassThru
    $installerExitCode = $installerProcess.ExitCode
    Write-Output "Docker Desktop installer exit code: $installerExitCode"
    if ($installerExitCode -notin @(0, 3010, 1641)) {
        throw "Docker Desktop installation failed with exit code $installerExitCode."
    }
    if ($installerExitCode -in @(3010, 1641)) {
        $rebootRequired = $true
    }

    if (-not (Test-Path -LiteralPath (Join-Path $installDir "Docker Desktop.exe"))) {
        throw "Docker Desktop installer completed, but the expected executable was not found in $installDir."
    }

    Write-Output "Docker Desktop installation files are in: $installDir"
    Write-Output "Docker WSL data root is configured as: $wslDataRoot"
    Write-Output "Reboot required: $rebootRequired"
    Write-Output "Installation log: $transcriptPath"

    [pscustomobject]@{
        Success = $true
        InstallDir = $installDir
        WslDataRoot = $wslDataRoot
        RebootRequired = $rebootRequired
        InstallerVersion = "4.101.0"
        LogPath = $transcriptPath
    } | ConvertTo-Json -Compress | Set-Content -LiteralPath (Join-Path $logDir "install-result.json") -Encoding UTF8

    if ($rebootRequired) {
        exit 3010
    }
    exit 0
} catch {
    Write-Error $_
    [pscustomobject]@{
        Success = $false
        Error = $_.Exception.Message
        LogPath = $transcriptPath
    } | ConvertTo-Json -Compress | Set-Content -LiteralPath (Join-Path $logDir "install-result.json") -Encoding UTF8
    exit 1
} finally {
    Stop-Transcript | Out-Null
}
