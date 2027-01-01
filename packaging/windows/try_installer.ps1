<#
For the automatic tests only: installs, starts, asks the page, uninstalls. Never run this on a
computer with a real study, because it checks what the uninstaller does to the data folder.
#>
param([switch]$Offline)     # the complete package, with every way to the internet closed
$ErrorActionPreference = "Stop"
if (-not $env:GITHUB_ACTIONS) { throw "This is only for the automatic tests" }
Set-Location (Split-Path (Split-Path $PSScriptRoot -Parent) -Parent)
$here = (Get-Location).Path
$setup = (Get-ChildItem dist\Stepclock-*-setup.exe | Where-Object { ($_.Name -match "offline") -eq [bool]$Offline } | Select-Object -First 1).FullName
$app = Join-Path $env:LOCALAPPDATA "Programs\Stepclock"
# Another folder than usual, with letters from another script, as somebody with a second disk has.
$home_ = Join-Path $env:RUNNER_TEMP "Zeitstudien $([char]0x9B8)$([char]0x9AE)$([char]0x9DF)"
$program = "$home_\env\Scripts\stepclock.exe"
function Must($ok, $what) { if (-not $ok) { throw "NOT TRUE: $what" }; Write-Host "ok  $what" }

# Removing the program deletes folders such as env, so it must not take a folder of somebody else.
$other = Join-Path $env:RUNNER_TEMP "somebody else"
New-Item -ItemType Directory "$other\env" | Out-Null
Set-Content "$other\env\mine.txt" "mine"
$p = Start-Process $setup "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /HOME=`"$other`"" -Wait -PassThru
Must ($p.ExitCode -ne 0 -and -not (Test-Path "$app\start.cmd")) "a folder with other files is refused"
Must ((Get-ChildItem $other -Recurse -File).Count -eq 1 -and (Get-Content "$other\env\mine.txt") -eq "mine") "nothing in it was touched"

$p = Start-Process $setup "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /TASKS=desktop /HOME=`"$home_`" /LOG=install.log" -Wait -PassThru
Must ($p.ExitCode -eq 0) "the installer finishes without an administrator"
Must (Test-Path "$app\start.cmd") "the program is in the folder of this user"
Must (Test-Path "$([Environment]::GetFolderPath('Desktop'))\Stepclock.lnk") "it is on the desktop"

# Python from the test computer must not help.
$env:PATH = ($env:PATH.Split(";") | Where-Object { $_ -notmatch "Python" }) -join ";"
if ($Offline) { $env:HTTPS_PROXY = "http://127.0.0.1:9"; $env:HTTP_PROXY = $env:HTTPS_PROXY }
& "$app\start.cmd" --cpu --quiet --prepare
Must ($LASTEXITCODE -eq 0) "the first start gets everything ready"
Must (-not (Test-Path "$home_\cache\archive-v0")) "what was only needed for that is gone"
Must (-not (Test-Path "$env:LOCALAPPDATA\Stepclock\env")) "everything went into the chosen folder"
$t = Measure-Command { & "$app\start.cmd" --cpu --quiet --prepare }
Must ($LASTEXITCODE -eq 0 -and $t.TotalSeconds -lt 20) "the second start has nothing to do"

# What is inside, with versions and licences, for the people who have to allow the program.
& $program parts --out "$here\dist"
Must (Test-Path "$here\dist\stepclock.cdx.json") "the list of parts is written"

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
    $refused = $false
    try { Invoke-WebRequest "http://127.0.0.1:8399/" -UseBasicParsing | Out-Null } catch { $refused = [int]$_.Exception.Response.StatusCode -eq 403 }
    Must $refused "without the key of this start the page stays closed"
    $key = (Get-Content "$home_\data-demo\open-8399.key" -Raw).Trim()
    Must ((Invoke-WebRequest "http://127.0.0.1:8399/" -Headers @{ "x-key" = $key } -UseBasicParsing).Content -match "First test") "the page is complete"
} finally {
    Get-Process stepclock, python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$home_*" } | Stop-Process -Force
}
Start-Sleep 2

# The way a person starts it: the last line of start.cmd, with the made-up study.
Must ((Get-Content "$app\first_start.py" -Raw) -match 'pythonw\.exe"\)\), "-m", "stepclock\.app\.desktop"') "a double click starts the window"
& "$home_\env\Scripts\python.exe" -c "import importlib.util as u, stepclock.app.window as w; print('window package:', bool(u.find_spec('webview'))); raise SystemExit(not w.possible())"
Must ($LASTEXITCODE -eq 0) "the window package and WebView2 are here"
$own = Start-Process "$home_\env\Scripts\pythonw.exe" "-m stepclock.app.desktop --data data-demo --encoder tiny --port 8398" -PassThru
$null = $own.Handle       # without this line PowerShell forgets the exit code
function Window { Get-Process python -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -eq "Stepclock" } | Select-Object -First 1 }
try {
    foreach ($i in 1..60) { if (Window) { break }; if ($own.HasExited) { break }; Start-Sleep 1 }
    Must (Window) "Stepclock has a window of its own"
    # The window comes first and says what it is doing. The page takes its place.
    foreach ($i in 1..90) {
        try { Invoke-RestMethod "http://127.0.0.1:8398/about" -TimeoutSec 2 | Out-Null; break } catch { Start-Sleep 1 }
    }
    Start-Sleep 8
    try {
        Add-Type -AssemblyName System.Windows.Forms, System.Drawing
        $size = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
        $picture = New-Object System.Drawing.Bitmap $size.Width, $size.Height
        [System.Drawing.Graphics]::FromImage($picture).CopyFromScreen(0, 0, 0, 0, $picture.Size)
        $picture.Save("$here\dist\window.png")
    } catch { Write-Host "no picture of the window: $_" }
    Must (Test-Path "$home_\data-demo\window\EBWebView") "the page is drawn by WebView2"
    Must ((Invoke-RestMethod "http://127.0.0.1:8398/about").program -eq "Stepclock") "the program answers behind it"
    (Window).CloseMainWindow() | Out-Null
    Must ($own.WaitForExit(30000)) "closing the window stops the program"
    Must ($own.ExitCode -eq 0) "and it ends without an error"
    $free = $false
    try { Invoke-RestMethod "http://127.0.0.1:8398/about" -TimeoutSec 3 | Out-Null } catch { $free = $true }
    Must $free "nothing goes on unseen"
    Must (-not (Test-Path "$home_\data-demo\open-8398.key")) "the key is gone after closing"
} finally {
    if (Test-Path "$home_\stepclock.log") { Get-Content "$home_\stepclock.log" }
    Get-Process stepclock, python, pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "$home_*" } | Stop-Process -Force
}
Start-Sleep 2

Set-Location $env:TEMP
$p = Start-Process "$app\unins000.exe" "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" -Wait -PassThru
foreach ($i in 1..30) { if (Test-Path $app) { Start-Sleep 1 } }
Must (-not (Test-Path "$app\start.cmd")) "the program is gone after the uninstall"
Must (Test-Path "$home_\data-demo\labels\stepclock.sqlite") "videos and labels are still there"

# And again, this time with the studies.
$p = Start-Process $setup "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /HOME=`"$home_`"" -Wait -PassThru
Must ($p.ExitCode -eq 0) "it can be installed again"
$p = Start-Process "$app\unins000.exe" "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DELETESTUDIES" -Wait -PassThru
foreach ($i in 1..30) { if (Test-Path "$home_\data-demo") { Start-Sleep 1 } }
Must (-not (Test-Path "$home_\data-demo")) "the studies are gone when somebody asks for that"
