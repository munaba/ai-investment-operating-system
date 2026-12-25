<#
.SYNOPSIS
    Prepare a Windows machine (the laptop) to be the AIOS server.

.DESCRIPTION
    Run once on the new machine, in PowerShell, after installing Git and
    Python 3.14. It:
      1. clones the repository (or reuses an existing checkout),
      2. creates .venv and installs requirements.txt,
      3. sets AIOS_REPO for this user,
      4. copies the job runner (ops\windows) to %LOCALAPPDATA%\AIOS\jobs,
      5. keeps the machine awake on AC power with the lid closed.
    It does not register the scheduled tasks: ops\windows\register_tasks.ps1
    does that, as the last step, once the database and .env are in place.
    It never copies secrets: copy .env yourself (see ops/README.md).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File ops\setup_server.ps1
#>
param(
    [string]$RepoDir = 'C:\AIOS',
    [string]$RepoUrl = 'https://github.com/munaba/ai-investment-operating-system.git',
    [switch]$SkipPower
)
$ErrorActionPreference = 'Stop'

function Step($text) { Write-Host "`n== $text" -ForegroundColor Cyan }
function Require($command, $hint) {
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) { throw "$command not found. $hint" }
}

Step 'Checking prerequisites'
Require git 'Install Git for Windows.'
Require py 'Install Python 3.14 from python.org (includes the py launcher).'
if ($RepoDir -ne 'C:\AIOS') {
    Write-Warning 'The files in ops\windows expect the checkout at C:\AIOS. Change that path in all three before registering the tasks.'
}

Step "Repository at $RepoDir"
if (-not (Test-Path (Join-Path $RepoDir '.git'))) {
    git clone $RepoUrl $RepoDir
} else {
    git -C $RepoDir fetch origin
    git -C $RepoDir status -sb | Select-Object -First 1
}

Step 'Python environment'
$python = Join-Path $RepoDir '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { py -3.14 -m venv (Join-Path $RepoDir '.venv') }
& $python -m pip install --upgrade pip | Out-Null
& $python -m pip install -r (Join-Path $RepoDir 'requirements.txt')
[Environment]::SetEnvironmentVariable('AIOS_REPO', $RepoDir, 'User')
$env:AIOS_REPO = $RepoDir
if (-not (Test-Path (Join-Path $RepoDir '.env'))) {
    Write-Warning '.env is missing. Copy it from the PC by hand (USB or password manager), never through git or chat.'
}

$jobs = Join-Path $env:LOCALAPPDATA 'AIOS\jobs'
Step "Job runner at $jobs"
New-Item -ItemType Directory -Force $jobs | Out-Null
Get-ChildItem (Join-Path $RepoDir 'ops\windows\*') -Include *.py, *.ps1 | ForEach-Object {
    Copy-Item $_.FullName $jobs -Force
    Write-Host "  $($_.Name)"
}

if (-not $SkipPower) {
    Step 'Power: never sleep on AC, lid close does nothing'
    powercfg /change standby-timeout-ac 0
    powercfg /change hibernate-timeout-ac 0
    powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
    powercfg /setactive SCHEME_CURRENT
    Write-Host '  Done. Also set Windows Update active hours to cover 08:00-23:00.'
}

Step 'Next'
Write-Host '  1. Copy .env from the PC by hand.'
Write-Host '  2. On the PC, after 16:00 WIB: ops\export_db_from_pc.ps1 -OutDir <USB or share>'
Write-Host '  3. Here: ops\import_db_on_laptop.ps1 -From <that folder>  (checks the hash, installs the database)'
Write-Host '  4. Last, here: ops\windows\register_tasks.ps1  (creates the three \AIOS\ tasks, active at once)'
