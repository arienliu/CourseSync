# CourseSync setup: guide step 2 in one command (M9, D71). Safe to run again; after `git pull` it updates.
#
#   powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
#
# 1. Python: creates the private environment .venv (needs Python 3.12+ through the `py` launcher).
# 2. Installs the program's one package (requirements.txt).
# 3. Checks this computer and folder (setup-check): folder, Python, Chrome, Git, Poppler, LibreOffice.
# 4. If Poppler or LibreOffice is missing, offers to install it with winget (asks first; -Yes skips the question).
# 5. Runs the automated tests.
# It never installs Python, Git or Chrome, and never touches config\ or your data (the tests use their own folders
# in data\). Every stop prints a reason code and its fix; the codes are explained in docs\GETTING_STARTED.md section 11.
# This file is ASCII on purpose: Windows PowerShell 5.1 misreads other characters in scripts without a BOM.
param([switch]$Yes)

$ErrorActionPreference = "Continue"   # pip and winget write notices to stderr; each step checks $LASTEXITCODE instead
$env:PYTHONUTF8 = "1"                 # Python's piped output in UTF-8, whatever the Windows language
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }   # ...and read as UTF-8 (paths with accents)
$root = Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $root      # Pop-Location in Stop-Setup and at the end: the caller's folder is left as it was
$venvPy = Join-Path $root ".venv\Scripts\python.exe"

function Stop-Setup([string]$code, [string]$fix) {
    Write-Host ""
    Write-Host "Setup stopped: $code" -ForegroundColor Red
    Write-Host "Fix: $fix"
    Write-Host "(Every code is explained in docs\GETTING_STARTED.md, section 11.)"
    Pop-Location
    exit 1
}

function Show-Step([string]$text) {
    Write-Host ""
    Write-Host "== $text" -ForegroundColor Cyan
}

function Get-Check {
    $raw = & $venvPy scripts/coursesync.py setup-check
    if ($LASTEXITCODE -ne 0) { Stop-Setup "setup_check_failed" "Report it with support-info (section 10)" }
    $parsed = $null
    try { $parsed = ($raw | Out-String | ConvertFrom-Json) } catch { $parsed = $null }
    if ($null -eq $parsed -or $null -eq $parsed.ok) { Stop-Setup "setup_check_failed" "Report it with support-info (section 10)" }
    return $parsed
}

# 1. Python and the private environment
Show-Step "1/5 Python environment (.venv)"
if (Test-Path -LiteralPath $venvPy) {
    # A .venv whose Python was uninstalled, or without pip, would fail at every run with a misleading message.
    & $venvPy -c "import pip" 2>$null
    if ($LASTEXITCODE -ne 0) { Stop-Setup "venv_failed" "The .venv folder is broken (its Python may have been removed): delete the .venv folder and run setup again" }
    Write-Host "ok    .venv is already there"
} else {
    if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
        Stop-Setup "python_not_found" "Install Python 3.12 or newer from https://www.python.org/downloads/windows/ (tick 'Add python.exe to PATH'), open a new PowerShell window, and run setup again. A Python from the Microsoft Store has no 'py' launcher: use the python.org installer"
    }
    # The newest suitable Python, not just py's default (which may be an older one).
    $chosen = $null
    foreach ($v in "-3.14", "-3.13", "-3.12", "-3") {
        $new = & py $v -c "import sys; print(sys.version_info >= (3, 12))" 2>$null
        if ($LASTEXITCODE -eq 0 -and "$new".Trim() -eq "True") { $chosen = $v; break }
    }
    if ($null -eq $chosen) {
        Stop-Setup "python_too_old" "Install Python 3.12 or newer from https://www.python.org/downloads/windows/, open a new PowerShell window, and run setup again"
    }
    & py $chosen -m venv .venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $venvPy)) {
        Stop-Setup "venv_failed" "Delete the .venv folder if there is one, and run setup again; if it stops again, report it"
    }
    Write-Host "made  .venv (Python $chosen)"
}

# 2. The program's package
Show-Step "2/5 Installing the program's package"
& $venvPy -m pip install --disable-pip-version-check --quiet -r requirements.txt
if ($LASTEXITCODE -ne 0) { Stop-Setup "pip_install_failed" "Check your internet connection and run setup again" }
Write-Host "ok    package installed"

# 3. Is this computer and folder ready?
Show-Step "3/5 Checking this computer and folder"
$check = Get-Check
foreach ($w in $check.warnings) { Write-Host "note  $($w.reason_code): $($w.fix)" -ForegroundColor Yellow }
$other = @($check.problems | Where-Object { $_.reason_code -ne "tool_missing" })
if ($other.Count -gt 0) {
    foreach ($p in $other) { Write-Host "stop  $($p.reason_code): $($p.fix)" -ForegroundColor Red }
    Stop-Setup $other[0].reason_code $other[0].fix
}
Write-Host "ok    folder, Python and Chrome"

# 4. Poppler and LibreOffice
Show-Step "4/5 Poppler and LibreOffice"
$missing = @($check.missing_tools)
if ($missing.Count -gt 0) {
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        Stop-Setup "winget_not_found" "Install 'App Installer' from the Microsoft Store (it brings winget), or install Poppler and LibreOffice by hand and set COURSESYNC_PDFINFO, COURSESYNC_PDFTOPPM, COURSESYNC_PDFTOTEXT and COURSESYNC_SOFFICE (guide step 2)"
    }
    foreach ($tool in $missing) {
        $answer = "n"
        if ($Yes) { $answer = "y" }
        elseif (-not [Console]::IsInputRedirected) {   # no person at the keyboard: never take silence as a yes
            try { $answer = Read-Host "Install $($tool.package) with winget now? [Y/n]" } catch { $answer = "n" }
            if ("$answer".Trim() -eq "") { $answer = "y" }
        }
        if ("$answer".Trim().ToLower() -notin @("y", "yes")) {
            Stop-Setup "tool_missing" "$($tool.install) , then run setup again"
        }
        Write-Host "      winget may ask you to accept its terms: answer Y"
        & winget install --id $tool.winget_id --exact --source winget
        if ($LASTEXITCODE -eq -1978335189) {   # winget: already installed, nothing to upgrade
            Stop-Setup "tool_missing" "winget says $($tool.package) is already installed, but in a folder CourseSync doesn't know: set its path in COURSESYNC_PDFINFO, COURSESYNC_PDFTOPPM and COURSESYNC_PDFTOTEXT (Poppler) or COURSESYNC_SOFFICE (LibreOffice), as guide step 2 says"
        }
        if ($LASTEXITCODE -ne 0) { Write-Host "      winget ended with code $LASTEXITCODE; checking again" -ForegroundColor Yellow }
    }
    $check = Get-Check
}
if (-not $check.ok) {   # also a COURSESYNC_... variable that points to a missing file (not in missing_tools)
    foreach ($p in $check.problems) { Write-Host "stop  $($p.reason_code): $($p.fix)" -ForegroundColor Red }
    $first = @($check.problems)[0]
    Stop-Setup $first.reason_code "$($first.fix) (if a tool was just installed: open a new PowerShell window and run setup again)"
}
Write-Host "ok    Poppler and LibreOffice found"

# 5. The automated tests (about one minute)
Show-Step "5/5 Running the automated tests (about one minute)"
$out = & $venvPy scripts/validate_m2.py 2>&1
$code = $LASTEXITCODE
$summary = $out | Where-Object { "$_" -like '{"tests":*' } | Select-Object -First 1
$folder = $out | Where-Object { "$_" -like '*m2-validation*' } | Select-Object -First 1
$line = "      $summary"
if ($summary) { Write-Host $line.Substring(0, [Math]::Min(120, $line.Length)) }
if ($code -ne 0) { Stop-Setup "tests_failed" "Report it with support-info (section 10); the details are in $folder\unittest.txt" }
if ("$summary" -notmatch '"tests": [1-9]') { Stop-Setup "tests_failed" "No tests were found or run; report it with support-info (section 10)" }
Write-Host "ok    all tests passed"

Write-Host ""
Write-Host "CourseSync is set up." -ForegroundColor Green
Write-Host "Next: $($check.next)"
Pop-Location
exit 0
