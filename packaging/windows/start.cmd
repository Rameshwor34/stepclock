@echo off
rem Starts Stepclock. This window is only here to get everything ready, then it closes.
title Stepclock
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0first_start.ps1"
if errorlevel 1 (
  pause
  exit /b 1
)
rem A program that was installed a moment ago is on the path of new windows only.
where ffmpeg >nul 2>nul || for /f "usebackq delims=" %%p in (`powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')"`) do set "PATH=%%p;%PATH%"
cd /d "%LOCALAPPDATA%\Stepclock"
set "TORCH_HOME=%LOCALAPPDATA%\Stepclock\model-code"
start "" env\Scripts\pythonw.exe -m stepclock.app.desktop
