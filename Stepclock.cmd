@echo off
rem Double-click this file to start Stepclock. Close its window to stop it.
title Stepclock
cd /d "%~dp0"
if not exist .venv\Scripts\stepclock.exe (
  echo Stepclock is not set up yet. Right-click scripts\setup_windows.ps1 and choose Run with PowerShell.
  pause
  exit /b 1
)
start "" .venv\Scripts\pythonw.exe -m stepclock.app.desktop
