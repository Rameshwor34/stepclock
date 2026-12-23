<#
Makes Stepclock ready on this computer: a private Python, the packages, the face detector.
Runs at every start and does nothing when this version is ready. Nothing is installed for other
users, and nothing outside %LOCALAPPDATA%\Stepclock is changed, except ffmpeg if you allow it.

  -Cpu     without a graphics card (used by the automatic tests)
  -Quiet   ask nothing
#>
param([switch]$Cpu, [switch]$Quiet)
$ErrorActionPreference = "Stop"
$App = $PSScriptRoot
$Home_ = Join-Path $env:LOCALAPPDATA "Stepclock"
$Env_ = Join-Path $Home_ "env"
$Python = Join-Path $Env_ "Scripts\python.exe"
$Stamp = Join-Path $Env_ "ready.txt"
$Uv = Join-Path $App "uv.exe"
# Everything stays in one folder, so that nothing is left behind elsewhere.
$env:UV_PYTHON_INSTALL_DIR = Join-Path $Home_ "python"
$env:UV_CACHE_DIR = Join-Path $Home_ "cache"
$Version = (Get-Content (Join-Path $App "version.txt") -Raw).Trim()
$Wheel = (Get-ChildItem (Join-Path $App "stepclock-*.whl") | Select-Object -First 1).FullName
# The checksum too, so that a newer build with the same version number is not skipped.
$Ready = "$Version $((Get-FileHash $Wheel -Algorithm SHA256).Hash)"

function Step($text) { Write-Host "`n== $text" -ForegroundColor Green }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (code $LASTEXITCODE)" } }

try {
    New-Item -ItemType Directory -Force $Home_ | Out-Null
    if ((Test-Path $Stamp) -and ((Get-Content $Stamp -Raw).Trim() -eq $Ready)) { exit 0 }

    Write-Host "Stepclock $Version gets ready. This happens once and needs the internet."
    Write-Host "With an NVIDIA card it downloads about 3 GB. If it stops, start Stepclock again."

    Step "1 of 4  A private Python"
    if (-not (Test-Path $Python)) {
        & $Uv venv $Env_ --clear --python 3.13 --python-preference only-managed
        Check "Getting Python"
    }

    Step "2 of 4  PyTorch, the largest part"
    $card = -not $Cpu -and (Get-Command nvidia-smi -ErrorAction SilentlyContinue)
    # The same choice as in scripts\setup_windows.ps1
    $build = if ($card) { "cu132" } else { "cpu" }
    & $Uv pip install --python $Python torch==2.16.0 --index-url "https://download.pytorch.org/whl/$build"
    Check "Getting PyTorch"

    Step "3 of 4  Stepclock and the other packages"
    & $Uv pip install --python $Python $Wheel --reinstall-package stepclock `
        -c (Join-Path $App "requirements.txt") -c (Join-Path $App "constraints.txt")
    Check "Getting the packages"

    Step "4 of 4  ffmpeg, which reads the videos"
    if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
        $yes = "n"
        if (-not $Quiet) {
            Write-Host "ffmpeg is a free program by others. Windows can install it for you with winget."
            $yes = Read-Host "Install it now? (y/n)"
        }
        if ($yes -eq "y") { & winget install --id Gyan.FFmpeg.Essentials -e --source winget }
        else { Write-Host "Without ffmpeg no video can be read. Later: winget install ffmpeg" -ForegroundColor Yellow }
    }

    & $Uv cache clean --quiet       # what a broken download left is only useful until here
    Set-Content $Stamp $Ready
    Write-Host "`nReady. Stepclock opens now." -ForegroundColor Green
    exit 0
} catch {
    Write-Host "`n$_" -ForegroundColor Red
    Write-Host "Check the internet connection and the free space (15 GB), then start Stepclock again."
    exit 1
}
