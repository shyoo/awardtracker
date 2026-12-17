# Award Tracker - Local Windows Deploy Script
# Builds the standalone executable and installs it to the local Windows default
# installation directory so changes can be tested immediately.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts\deploy-win.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\deploy-win.ps1 -AutoKill
#   powershell -ExecutionPolicy Bypass -File scripts\deploy-win.ps1 -AutoKill -Launch
#   powershell -ExecutionPolicy Bypass -File scripts\deploy-win.ps1 -SkipBuild -InstallDir "C:\Custom\AwardTracker"

[CmdletBinding()]
param(
    [switch]$AutoKill,
    [switch]$SkipBuild,
    [switch]$Launch,
    [switch]$Elevate,
    [switch]$NoElevate,
    [string]$InstallDir = "",
    [string]$SourceExe = ""
)

$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $RepoRoot

function Resolve-DefaultInstallDir {
    # 1. Match packaging/installer.iss registry lookup so upgrades land in the
    #    existing installation directory regardless of 32-bit/64-bit Program Files.
    $regPaths = @(
        'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AwardTracker_is1',
        'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Award Tracker_is1',
        'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\AwardTracker_is1',
        'HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Award Tracker_is1',
        'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AwardTracker_is1',
        'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Award Tracker_is1'
    )
    foreach ($regPath in $regPaths) {
        if (Test-Path $regPath) {
            try {
                $props = Get-ItemProperty -LiteralPath $regPath -ErrorAction Stop
                $loc = $props.InstallLocation
                if (-not $loc -and $props.UninstallString) {
                    $clean = $props.UninstallString.Trim().Trim('"')
                    $idx = $clean.ToLowerInvariant().IndexOf('\unins')
                    if ($idx -gt 0) {
                        $loc = $clean.Substring(0, $idx)
                    }
                }
                if ($loc) {
                    $loc = $loc.Trim().TrimEnd('\')
                    if ($loc -and ($loc -notlike "*$env:APPDATA*")) {
                        return $loc
                    }
                }
            } catch {
                # Ignore unreadable registry keys and continue probing.
            }
        }
    }

    # 2. Check existing common installation folders.
    $candidates = @()
    if (${env:ProgramFiles(x86)}) {
        $candidates += (Join-Path ${env:ProgramFiles(x86)} 'AwardTracker')
    }
    if ($env:ProgramFiles) {
        $candidates += (Join-Path $env:ProgramFiles 'AwardTracker')
    }
    if ($env:LOCALAPPDATA) {
        $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\AwardTracker')
    }
    foreach ($candidate in $candidates) {
        if (Test-Path (Join-Path $candidate 'awardtracker.exe')) {
            return $candidate
        }
    }

    # 3. Default matching Inno Setup {autopf}\AwardTracker.
    if (${env:ProgramFiles(x86)}) {
        return (Join-Path ${env:ProgramFiles(x86)} 'AwardTracker')
    }
    return (Join-Path $env:ProgramFiles 'AwardTracker')
}

function Get-Sha256Hex {
    param([string]$Path)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $stream = [System.IO.File]::OpenRead($Path)
        try {
            $bytes = $sha.ComputeHash($stream)
            return ([System.BitConverter]::ToString($bytes) -replace '-', '')
        } finally {
            $stream.Dispose()
        }
    } finally {
        $sha.Dispose()
    }
}

function Test-DirectoryWritable {
    param([string]$Path)
    try {
        $probeDir = $Path
        while ($probeDir -and -not (Test-Path -LiteralPath $probeDir)) {
            $parent = Split-Path -Parent $probeDir
            if ($parent -eq $probeDir) { break }
            $probeDir = $parent
        }
        if (-not $probeDir -or -not (Test-Path -LiteralPath $probeDir)) {
            return $false
        }
        $probeFile = Join-Path $probeDir (".awardtracker-write-test-" + [guid]::NewGuid().ToString("N") + ".tmp")
        [System.IO.File]::WriteAllText($probeFile, "ok")
        Remove-Item -LiteralPath $probeFile -Force -ErrorAction SilentlyContinue
        return $true
    } catch {
        return $false
    }
}

function Stop-RunningAwardTracker {
    param([switch]$AllowKill)
    $procs = @(Get-Process -Name 'awardtracker' -ErrorAction SilentlyContinue)
    if ($procs.Count -eq 0) {
        return
    }

    Write-Host "Running awardtracker.exe process(es) detected:" -ForegroundColor Yellow
    foreach ($p in $procs) {
        $procPath = ""
        try { $procPath = $p.Path } catch { $procPath = "<unknown>" }
        Write-Host ("  PID {0}: {1}" -f $p.Id, $procPath) -ForegroundColor Yellow
    }

    if (-not $AllowKill) {
        Write-Error "Award Tracker is currently running. Close it from the system tray or re-run with -AutoKill."
        Exit 1
    }

    Write-Host "Stopping running awardtracker.exe process(es) (-AutoKill)..." -ForegroundColor Yellow
    foreach ($p in $procs) {
        try {
            Stop-Process -Id $p.Id -Force -ErrorAction Stop
        } catch {
            Write-Warning "Failed to stop PID $($p.Id): $_"
        }
    }

    # Wait up to 5 seconds for file locks to release.
    $deadline = (Get-Date).AddSeconds(5)
    while ((Get-Date) -lt $deadline) {
        $remaining = @(Get-Process -Name 'awardtracker' -ErrorAction SilentlyContinue)
        if ($remaining.Count -eq 0) {
            break
        }
        Start-Sleep -Milliseconds 250
    }

    $stillRunning = @(Get-Process -Name 'awardtracker' -ErrorAction SilentlyContinue)
    if ($stillRunning.Count -gt 0) {
        Write-Error "Could not terminate all running awardtracker.exe processes (may require Administrator privileges)."
        Exit 1
    }
    Write-Host "Stopped running awardtracker.exe process(es)." -ForegroundColor Green
}

if (-not $InstallDir) {
    $InstallDir = Resolve-DefaultInstallDir
}
if (-not $SourceExe) {
    $SourceExe = Join-Path $RepoRoot 'dist\awardtracker.exe'
}

Write-Host "==================================================" -ForegroundColor Cyan
Write-Host "      Award Tracker Local Deploy (Windows)        " -ForegroundColor Cyan
Write-Host "==================================================" -ForegroundColor Cyan
Write-Host "Target Install Dir : $InstallDir" -ForegroundColor White
Write-Host "Auto-Kill Running  : $AutoKill" -ForegroundColor White

# 1. Check / stop any running process before building or copying.
Stop-RunningAwardTracker -AllowKill:$AutoKill

# 2. Build standalone executable unless -SkipBuild was requested.
if (-not $SkipBuild) {
    Write-Host "`nBuilding standalone executable..." -ForegroundColor Yellow
    & powershell -ExecutionPolicy Bypass -File (Join-Path $RepoRoot 'scripts\build-win.ps1')
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Build failed with exit code $LASTEXITCODE."
        Exit $LASTEXITCODE
    }
}

if (-not (Test-Path -LiteralPath $SourceExe)) {
    Write-Error "Executable not found at '$SourceExe'. Run without -SkipBuild to build it first."
    Exit 1
}

$TargetExe = Join-Path $InstallDir 'awardtracker.exe'
$SourceHash = Get-Sha256Hex -Path $SourceExe

# 3. Check write permission to the installation directory.
$CanWrite = Test-DirectoryWritable -Path $InstallDir
if (-not $CanWrite) {
    if ($Elevate -and -not $NoElevate) {
        Write-Host "`nAdministrator privileges are required to write to '$InstallDir'." -ForegroundColor Yellow
        Write-Host "Requesting elevation via Windows UAC..." -ForegroundColor Yellow

        $argList = @(
            '-NoProfile',
            '-ExecutionPolicy', 'Bypass',
            '-File', ('"' + $PSCommandPath + '"'),
            '-SkipBuild',
            '-NoElevate',
            '-SourceExe', ('"' + $SourceExe + '"'),
            '-InstallDir', ('"' + $InstallDir + '"')
        )
        if ($AutoKill) { $argList += '-AutoKill' }
        if ($Launch) { $argList += '-Launch' }

        $proc = Start-Process -FilePath 'powershell.exe' -ArgumentList $argList -Verb RunAs -Wait -PassThru
        if ($proc.ExitCode -ne 0) {
            Write-Error "Elevated deploy exited with code $($proc.ExitCode)."
            Exit $proc.ExitCode
        }
        Exit 0
    }

    Write-Error (
        "Write permission denied for '$InstallDir' (Administrator privileges required).`n" +
        "Re-run from an Administrator PowerShell, re-run with -Elevate to trigger UAC, " +
        "or choose a user-writable folder with -InstallDir.`n" +
        "Manual elevated command:`n" +
        "  powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`" -SkipBuild" +
        ($(if ($AutoKill) { " -AutoKill" } else { "" })) +
        ($(if ($Launch) { " -Launch" } else { "" })) +
        " -SourceExe `"$SourceExe`" -InstallDir `"$InstallDir`""
    )
    Exit 1
}

# 4. Copy binary and license files into the installation directory.
if (-not (Test-Path -LiteralPath $InstallDir)) {
    New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
}

Write-Host "`nDeploying '$SourceExe' -> '$TargetExe'..." -ForegroundColor Yellow
Copy-Item -LiteralPath $SourceExe -Destination $TargetExe -Force

foreach ($extra in @('LICENSE', 'NOTICE')) {
    $extraSrc = Join-Path $RepoRoot $extra
    if (Test-Path -LiteralPath $extraSrc) {
        Copy-Item -LiteralPath $extraSrc -Destination (Join-Path $InstallDir $extra) -Force
    }
}

# 5. Verify deployed executable matches the built binary.
$TargetHash = Get-Sha256Hex -Path $TargetExe
if ($TargetHash -ne $SourceHash) {
    Write-Error "Verification failed: SHA256 mismatch after copy ($TargetHash != $SourceHash)."
    Exit 1
}

$fileInfo = Get-Item -LiteralPath $TargetExe
$sizeMB = [Math]::Round($fileInfo.Length / 1MB, 2)
Write-Host "`n==================================================" -ForegroundColor Green
Write-Host "        LOCAL DEPLOY COMPLETED SUCCESSFULLY!      " -ForegroundColor Green
Write-Host "==================================================" -ForegroundColor Green
Write-Host "Installed : $TargetExe ($sizeMB MB)" -ForegroundColor White
Write-Host "SHA256    : $TargetHash" -ForegroundColor Gray

if ($Launch) {
    Write-Host "Launching Award Tracker..." -ForegroundColor Cyan
    Start-Process -FilePath $TargetExe
}
