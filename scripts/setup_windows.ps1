<#
Sets Stepclock up on a Windows laptop and measures the GPU (phase 0).

  powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
  ... -Weights     also downloads the 5.15 GB video model from Meta
  ... -Cpu         without a graphics card (used by the automatic tests)

It creates .venv in this folder and installs nothing outside it. If Python or ffmpeg is missing, it
stops and tells you the one command to run. You can run it again at any time.
#>
param([switch]$Weights, [switch]$Cpu)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
$Cuda = "cu132"     # must match a choice on https://pytorch.org/get-started/locally/

function Step($text) { Write-Host "`n== $text" -ForegroundColor Green }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (code $LASTEXITCODE)" } }

Step "1 of 6  Python and ffmpeg"
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    throw "ffmpeg is missing. Run: winget install ffmpeg, open a new window, and start again"
}
$python = ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $found = $null
    foreach ($v in "3.13", "3.12") {
        try { & py "-$v" -c "import sys" 2>$null; if ($LASTEXITCODE -eq 0) { $found = $v; break } } catch { }
    }
    if (-not $found) { throw "Python 3.13 or 3.12 is missing. Run: winget install Python.Python.3.13, open a new window, and start again" }
    & py "-$found" -m venv .venv
    Check "Creating .venv"
}
& $python --version

Step "2 of 6  PyTorch"
$index = if ($Cpu) { "cpu" } else { $Cuda }
& $python -m pip install --quiet --upgrade pip
Check "Updating pip"
$lock = "torch-$index.lock"         # with checksums, if scripts\lock.py --torch wrote them
if (Test-Path $lock) { & $python -m pip install --no-deps --require-hashes -r $lock --index-url "https://download.pytorch.org/whl/$index" }
else { & $python -m pip install --no-deps torch==2.16.0 torchvision==0.29.2 --index-url "https://download.pytorch.org/whl/$index" }
Check "Installing torch"

Step "3 of 6  The other packages, and Stepclock itself"
& $python -m pip install --quiet --no-deps --require-hashes -r requirements.lock
Check "Installing the packages"
& $python -m pip install --quiet --no-deps -e .
Check "Installing Stepclock"

Step "4 of 6  The commit rule"
if (Test-Path .git) { Copy-Item hooks\commit-msg .git\hooks\commit-msg -Force }

if ($Weights -and -not (Test-Path weights\vitl.pt)) {
    Step "The video model, 5.15 GB. If it stops, run the script again and it goes on"
    New-Item -ItemType Directory -Force weights | Out-Null
    & curl.exe -L --fail -C - -o weights\vitl.part "https://dl.fbaipublicfiles.com/vjepa2/vjepa2_1_vitl_dist_vitG_384.pt"
    Check "The download"
    Move-Item weights\vitl.part weights\vitl.pt
}
if ((Test-Path weights\vitl.pt) -and -not (Test-Path weights\vitl.small.pt)) {
    & $python -m stepclock.cli slim
    Check "Making the small weights file"
}
& $python -m stepclock.cli detector      # 0.2 MB. Without it only blurring does not work
if ($LASTEXITCODE -ne 0) { Write-Host "No face detector yet. Run: .venv\Scripts\stepclock detector" -ForegroundColor Yellow }

Step "5 of 6  Tests"
& $python -m pytest -q
Check "The tests"

Step "6 of 6  This laptop"
& $python -m stepclock.cli doctor      # a missing weight file is fine at this point
if (-not $Cpu) {
    & $python -m stepclock.cli bench
    Check "The speed measurement"
}
Write-Host "`nReady. Double-click Stepclock.cmd to start, or try: .venv\Scripts\stepclock demo" -ForegroundColor Green
exit 0
