<#
Builds dist\Stepclock-<version>-setup.exe. Needs Python 3.12 or newer and Inno Setup 6.
#>
$ErrorActionPreference = "Stop"
Set-Location (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent)
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (code $LASTEXITCODE)" } }

$files = "build\installer"
if (Test-Path $files) { throw "$files is there from an earlier build. Delete it first" }
New-Item -ItemType Directory -Force $files, "build\uv", "dist" | Out-Null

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

Copy-Item requirements.txt, constraints.txt, packaging\windows\start.cmd, packaging\windows\first_start.ps1, stepclock\app\static\stepclock.ico $files
Set-Content "$files\version.txt" $version

$iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) { throw "Inno Setup 6 is missing: winget install JRSoftware.InnoSetup" }
& $iscc /Qp "/DVersion=$version" "/DFiles=$((Resolve-Path $files).Path)" "/O$((Resolve-Path dist).Path)" packaging\windows\stepclock.iss
Check "Building the installer"
Get-ChildItem dist | Format-Table Name, Length
