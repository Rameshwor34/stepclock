<#
For the automatic tests only: installs, starts, asks the page, uninstalls. Never run this on a
computer with a real study, because it checks what the uninstaller does to the data folder.
#>
$ErrorActionPreference = "Stop"
if (-not $env:GITHUB_ACTIONS) { throw "This is only for the automatic tests" }
Set-Location (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent)
$setup = (Get-ChildItem dist\Stepclock-*-setup.exe | Select-Object -First 1).FullName
$app = Join-Path $env:LOCALAPPDATA "Programs\Stepclock"
$home_ = Join-Path $env:LOCALAPPDATA "Stepclock"
$program = "$home_\env\Scripts\stepclock.exe"
function Must($ok, $what) { if (-not $ok) { throw "NOT TRUE: $what" }; Write-Host "ok  $what" }

$p = Start-Process $setup "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /TASKS=desktop /LOG=install.log" -Wait -PassThru
Must ($p.ExitCode -eq 0) "the installer finishes without an administrator"
Must (Test-Path "$app\start.cmd") "the program is in the folder of this user"
Must (Test-Path "$([Environment]::GetFolderPath('Desktop'))\Stepclock.lnk") "it is on the desktop"

# Python from the test computer must not help.
$env:PATH = ($env:PATH.Split(";") | Where-Object { $_ -notmatch "Python" }) -join ";"
powershell -NoProfile -ExecutionPolicy Bypass -File "$app\first_start.ps1" -Cpu -Quiet
Must ($LASTEXITCODE -eq 0) "the first start gets everything ready"
$t = Measure-Command { powershell -NoProfile -ExecutionPolicy Bypass -File "$app\first_start.ps1" -Cpu -Quiet }
Must ($LASTEXITCODE -eq 0 -and $t.TotalSeconds -lt 20) "the second start has nothing to do"

New-Item -ItemType Directory -Force $home_ | Out-Null
Set-Location $home_
& $program demo
Must ($LASTEXITCODE -eq 0) "the made-up study runs from the first picture to the Excel sheet"
$server = Start-Process $program "app --data data-demo --encoder tiny --port 8399" -PassThru -WindowStyle Hidden
try {
    $about = $null
    foreach ($i in 1..60) {
        try { $about = Invoke-RestMethod "http://127.0.0.1:8399/about"; break } catch { Start-Sleep 1 }
    }
    Must ($about.program -eq "Stepclock") "the page answers"
    Must ((Invoke-WebRequest "http://127.0.0.1:8399/" -UseBasicParsing).Content -match "First test") "the page is complete"
} finally {
    Get-Process stepclock, python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$home_*" } | Stop-Process -Force
}
Start-Sleep 2

Set-Location $env:TEMP
$p = Start-Process "$app\unins000.exe" "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" -Wait -PassThru
foreach ($i in 1..30) { if (Test-Path $app) { Start-Sleep 1 } }
Must (-not (Test-Path "$app\start.cmd")) "the program is gone after the uninstall"
Must (Test-Path "$home_\data-demo\labels\stepclock.sqlite") "videos and labels are still there"
