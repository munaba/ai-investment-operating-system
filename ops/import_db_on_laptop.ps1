<#
.SYNOPSIS
    Install the handed-over AIOS database on the laptop and start its tasks.

.DESCRIPTION
    Checks the SHA-256 written by export_db_from_pc.ps1, keeps any existing
    database (with its -wal and -shm files) as a dated copy, installs the new
    one, runs an integrity check and one scheduler tick, then enables the
    \AIOS\ scheduled tasks. If they do not exist yet it says how to register
    them.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File ops\import_db_on_laptop.ps1 -From E:\aios-handover
#>
param(
    [Parameter(Mandatory = $true)][string]$From,
    [string]$RepoDir = $(if ($env:AIOS_REPO) { $env:AIOS_REPO } else { 'C:\AIOS' }),
    [string]$Python = (Join-Path $RepoDir '.venv\Scripts\python.exe'),
    [switch]$SkipTasks
)
$ErrorActionPreference = 'Stop'
$source = Join-Path $From 'investment_platform.db'
$expected = (Get-Content (Join-Path $From 'investment_platform.db.sha256') -Raw).Trim()
if ((Get-FileHash $source -Algorithm SHA256).Hash -ne $expected) { throw 'Hash mismatch: the copy is damaged. Export again.' }
if (-not (Test-Path (Join-Path $RepoDir '.env'))) { throw '.env is missing in the repository. Copy it first.' }
$tasks = @(if (-not $SkipTasks) { Get-ScheduledTask -TaskPath '\AIOS\' -ErrorAction SilentlyContinue })
if ($tasks | Where-Object State -ne 'Disabled') {
    throw "The \AIOS\ tasks are active here and may write during the import. Run this first: Get-ScheduledTask -TaskPath '\AIOS\' | Disable-ScheduledTask"
}

$dataDir = Join-Path $RepoDir 'data'
New-Item -ItemType Directory -Force $dataDir | Out-Null
$db = Join-Path $dataDir 'investment_platform.db'
$keep = "$db.before-import-$(Get-Date -Format yyyyMMddHHmmss)"
# A leftover -wal would be replayed into the new database, so it moves too.
# Same suffix on the kept copy: it still opens with all of its rows.
foreach ($suffix in '', '-wal', '-shm') {
    if (Test-Path "$db$suffix") {
        Move-Item "$db$suffix" "$keep$suffix"
        Write-Host "  previous file kept as $keep$suffix"
    }
}
Copy-Item $source $db
if ((Get-FileHash $db -Algorithm SHA256).Hash -ne $expected) { throw 'Installed file hash differs; no task was enabled.' }
Write-Host "== Database installed ($expected)"

$check = & $Python -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print(c.execute('pragma integrity_check').fetchone()[0])" $db
if ($check -ne 'ok') { throw "Integrity check failed: $check" }
Write-Host '== Integrity ok; one scheduler tick (outside market hours it only checks data health)'
Push-Location $RepoDir
try { $env:PYTHONPATH = '.'; & $Python main.py scheduler idx-tick | Select-String 'IDX SCHEDULER TICK|  - ' } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { throw 'The scheduler tick failed; no task was enabled. Run: python main.py doctor' }

if ($SkipTasks) {
    Write-Host '== Scheduled tasks left alone (-SkipTasks)'
} elseif ($tasks) {
    Write-Host '== Enabling the \AIOS\ scheduled tasks on this laptop'
    $tasks | Enable-ScheduledTask -ErrorAction Stop | ForEach-Object { Write-Host "  enabled $($_.TaskName)" }
    Write-Host '  Watch %LOCALAPPDATA%\AIOS\jobs\runner.log on the next trading day.'
} else {
    Write-Host '== No \AIOS\ scheduled tasks yet. Last step, register them (setup_server.ps1 has put the job files in place):'
    Write-Host "  powershell -ExecutionPolicy Bypass -File $RepoDir\ops\windows\register_tasks.ps1"
}
