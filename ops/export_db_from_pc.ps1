<#
.SYNOPSIS
    Hand the AIOS database over from the old machine: stop its AIOS tasks,
    take a verified backup and copy that backup with its SHA-256 hash.

.DESCRIPTION
    Run on the old machine after the market closes (it refuses 08:00-16:00
    WIB on weekdays unless -Force). The \AIOS\ scheduled tasks are disabled
    first, so nothing writes any more and the copy is the final state. What
    is handed over is the backup file `main.py backup` has just made, not
    data\investment_platform.db itself: the newest rows of a live SQLite
    database can still be in its -wal file, which a plain copy misses.

    The tasks stay disabled: the new machine takes over. To roll back, run:
    Get-ScheduledTask -TaskPath '\AIOS\' | Enable-ScheduledTask

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File ops\export_db_from_pc.ps1 -OutDir E:\aios-handover
#>
param(
    [Parameter(Mandatory = $true)][string]$OutDir,
    [string]$RepoDir = $(if ($env:AIOS_REPO) { $env:AIOS_REPO } else { 'C:\AIOS' }),
    [string]$Python = (Join-Path $RepoDir '.venv\Scripts\python.exe'),
    [switch]$SkipTasks,
    [switch]$Force
)
$ErrorActionPreference = 'Stop'
$wib = [System.TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([DateTime]::UtcNow, 'SE Asia Standard Time')
if (-not $Force -and $wib.DayOfWeek -notin 'Saturday', 'Sunday' -and $wib.Hour -ge 8 -and $wib.Hour -lt 16) {
    throw "It is $($wib.ToString('HH:mm')) WIB on a weekday; the scheduler may be writing. Run after 16:00 or use -Force."
}

if (-not $SkipTasks) {
    Write-Host '== Disabling the \AIOS\ scheduled tasks on this machine'
    $tasks = @(Get-ScheduledTask -TaskPath '\AIOS\' -ErrorAction SilentlyContinue)
    if (-not $tasks) { Write-Warning 'No \AIOS\ tasks found. Make sure nothing else here writes to the database.' }
    $tasks | Disable-ScheduledTask -ErrorAction Stop | ForEach-Object { Write-Host "  disabled $($_.TaskName)" }
    # Disabling does not stop a run in progress; run_job.py ends one after 700 s.
    $deadline = (Get-Date).AddMinutes(13)
    while (Get-ScheduledTask -TaskPath '\AIOS\' -ErrorAction SilentlyContinue | Where-Object State -ne 'Disabled') {
        if ((Get-Date) -gt $deadline) { throw 'An \AIOS\ task is still running; nothing was copied. The tasks remain disabled.' }
        Write-Host '  a job is still running, waiting 10 s'
        Start-Sleep -Seconds 10
    }
}

Write-Host '== Verified backup'
$started = Get-Date
Push-Location $RepoDir
try { & $Python main.py backup --keep 14 } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { throw 'Backup failed; nothing was copied. The tasks remain disabled.' }
$backups = Join-Path $RepoDir 'data\backups\investment_platform_*.db'
$backup = Get-ChildItem $backups -ErrorAction SilentlyContinue |
    Where-Object LastWriteTime -ge $started | Sort-Object LastWriteTime | Select-Object -Last 1
if (-not $backup) { throw "No fresh backup at $backups; nothing was copied. The tasks remain disabled." }

Write-Host "== Copying $($backup.Name) to $OutDir"
New-Item -ItemType Directory -Force $OutDir | Out-Null
$target = Join-Path $OutDir 'investment_platform.db'
Copy-Item $backup.FullName $target -Force
$hashSource = (Get-FileHash $backup.FullName -Algorithm SHA256).Hash
$hashCopy = (Get-FileHash $target -Algorithm SHA256).Hash
if ($hashSource -ne $hashCopy) { throw 'Copy hash differs from the source; try again.' }
Set-Content -Path (Join-Path $OutDir 'investment_platform.db.sha256') -Value $hashCopy -Encoding ascii
Write-Host "  SHA256 $hashCopy"
Write-Host 'Done. Now run ops\import_db_on_laptop.ps1 -From <this folder> on the new machine.'
