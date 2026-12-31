@echo off
rem Starts Stepclock. This window is only here to get everything ready, then it closes.
title Stepclock
chcp 65001 >nul
setlocal
rem The installer writes home.txt when somebody chose another folder for the studies.
set "STEPCLOCK_HOME=%LOCALAPPDATA%\Stepclock"
if exist "%~dp0home.txt" set /p STEPCLOCK_HOME=<"%~dp0home.txt"
rem Everything stays in one folder, so that nothing is left behind elsewhere.
set "UV_PYTHON_INSTALL_DIR=%STEPCLOCK_HOME%\python"
set "UV_CACHE_DIR=%STEPCLOCK_HOME%\cache"
set "UV_SYSTEM_CERTS=true"
rem The package for computers without internet brings Python and all wheels along.
if exist "%~dp0wheels" (
  set "UV_PYTHON_INSTALL_DIR=%~dp0python"
  set "UV_OFFLINE=1"
)
"%~dp0uv.exe" run --quiet --no-project --no-config --python 3.13 --managed-python "%~dp0first_start.py" %*
if errorlevel 1 (
  echo.
  echo Stepclock could not get ready. The reason stands above.
  echo %* | find "--quiet" >nul || pause
  exit /b 1
)
