<#
Builds dist\Stepclock-<version>-setup.exe. Needs Python 3.12 or newer and Inno Setup 6.3 or newer.

  -Release        the version carries no commit. The workflow for a new tag uses this
  -Offline cpu    a complete package for computers without internet, without a graphics card
  -Offline cu132  the same for NVIDIA cards, about 3 GB in parts of 1.9 GB
#>
param([switch]$Release, [ValidateSet("", "cpu", "cu132")][string]$Offline = "")
$ErrorActionPreference = "Stop"
Set-Location (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent)
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (code $LASTEXITCODE)" } }

$files = "build\installer"
if (Test-Path $files) { throw "$files is there from an earlier build. Delete it first" }
New-Item -ItemType Directory -Force $files, "build\uv", "dist" | Out-Null

# Every build but a release names its commit, because many commits share one version number.
$commit = if ($Release) { "" } else { git rev-parse --short HEAD }
Set-Content stepclock\commit.txt "$commit" -NoNewline
python -m pip wheel . --no-deps --wheel-dir $files
Check "Building the package"
$wheel = Get-ChildItem "$files\stepclock-*.whl" | Select-Object -First 1
$version = $wheel.Name.Split("-")[1]

# uv sets up Python at the first start. Its licence, MIT or Apache 2.0, allows passing it on.
python -m pip download uv==0.14.0 --no-deps --only-binary=:all: --platform win_amd64 -d build\uv
Check "Getting uv"
$uv = Get-ChildItem build\uv\uv-*.whl | Select-Object -First 1
$hash = (Get-FileHash $uv.FullName -Algorithm SHA256).Hash
if ($hash -ne "BF2AA77B0798DDC74520593C4A89F37DECA603761EEC08A792587A934F42ECB3") { throw "uv has another checksum" }
Copy-Item $uv.FullName build\uv\uv.zip
Expand-Archive build\uv\uv.zip build\uv\open
Copy-Item (Get-ChildItem build\uv\open -Recurse -Filter uv.exe | Select-Object -First 1).FullName $files
Get-ChildItem build\uv\open -Recurse -Filter "LICENSE*" | ForEach-Object { Copy-Item $_.FullName "$files\uv-$($_.Name).txt" }

Remove-Item stepclock\commit.txt
Copy-Item packaging\windows\program.lock, packaging\windows\start.cmd, packaging\windows\first_start.py, stepclock\app\static\stepclock.ico $files
if (Test-Path torch-*.lock) { Copy-Item torch-*.lock $files }
Set-Content "$files\version.txt" $version

$more = @()
if ($Offline) {
    New-Item -ItemType Directory "$files\wheels" | Out-Null
    # Made on this computer, so that a package without a finished wheel is built now and not later.
    python -m pip wheel --no-deps --require-hashes -r packaging\windows\program.lock -w "$files\wheels"
    Check "Collecting the packages"
    python packaging\windows\add_built.py $files
    Check "Adding the checksums of what was built here"
    if (Test-Path "torch-$Offline.lock") {
        python -m pip download --no-deps --require-hashes -r "torch-$Offline.lock" -d "$files\wheels" --index-url "https://download.pytorch.org/whl/$Offline"
    } else {
        python -m pip download --no-deps torch==2.16.0 torchvision==0.29.2 -d "$files\wheels" --index-url "https://download.pytorch.org/whl/$Offline"
    }
    Check "Collecting PyTorch"
    Remove-Item "$files\torch-*.lock" -ErrorAction SilentlyContinue
    if (Test-Path "torch-$Offline.lock") { Copy-Item "torch-$Offline.lock" $files }
    $env:UV_PYTHON_INSTALL_DIR = "$((Resolve-Path $files).Path)\python"
    & "$files\uv.exe" python install 3.13
    Check "Getting Python"
    $more = @("/DOffline=1")
}

$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) { throw "Inno Setup 6 is missing: winget install JRSoftware.InnoSetup" }
& $iscc /Qp @more "/DVersion=$version" "/DFiles=$((Resolve-Path $files).Path)" "/O$((Resolve-Path dist).Path)" packaging\windows\stepclock.iss
Check "Building the installer"
# Checksums for the page of the release. Compare one with: Get-FileHash <file>
Get-ChildItem dist -File | Where-Object { $_.Name -ne "SHA256SUMS.txt" } | ForEach-Object {
    "$((Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower())  $($_.Name)"
} | Set-Content dist\SHA256SUMS.txt
Get-ChildItem dist | Format-Table Name, Length
