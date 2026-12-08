@echo off
setlocal enabledelayedexpansion
title Strata Qwen4 tier switcher

rem ---- Auto-detect the Strata install (no hardcoded user name) ----
set "T="
if defined STRATA_TERMINAL if exist "%STRATA_TERMINAL%\serve\server.py" set "T=%STRATA_TERMINAL%"
if not defined T (
  for /d %%D in ("%LOCALAPPDATA%\Strata\terminal\*") do (
    if not defined T if exist "%%D\serve\server.py" set "T=%%~fD"
  )
)
if not defined T (
  echo [x] Strata install not found under %LOCALAPPDATA%\Strata\terminal\
  echo     Set STRATA_TERMINAL to ...\Strata\terminal\^<version^>
  exit /b 1
)
set "PYTHONPATH=%T%"

rem ---- Project root = folder holding this script ----
set "ROOT=%~dp0"
set "ROOT=%ROOT:~0,-1%"
set "PROFILES=%ROOT%\profiles"

if "%~1"=="" goto :usage
if /I "%~1"=="stop" goto :stop

set "NAME=%~1"
set "PORT=18086"
if /I "%NAME%"=="mid"   set "PORT=18087"
if /I "%NAME%"=="light" set "PORT=18088"
if /I "%NAME%"=="max"   set "PORT=18086"

set "CFG=%PROFILES%\run-q4-256k-%NAME%.json"
if not exist "%CFG%" (
  echo [x] Config not found: %CFG%
  echo     Run first:  python configure.py
  goto :usage
)

echo [1/2] stopping any running model ...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'strata.exe' -or ($_.Name -eq 'python.exe' -and $_.CommandLine -match 'server.py') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
timeout /t 6 /nobreak >nul

echo [2/2] starting profile "%NAME%" on port %PORT% ...
echo       first minute loads experts into RAM; the PC may stutter - normal.
"%T%\python\python.exe" -u "%T%\serve\server.py" --engine strata --config "%CFG%" --host 127.0.0.1 --port %PORT%
goto :eof

:stop
echo stopping ...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'strata.exe' -or ($_.Name -eq 'python.exe' -and $_.CommandLine -match 'server.py') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
echo stopped.
goto :eof

:usage
echo.
echo   Usage:  strata-tier.bat ^<max^|mid^|light^|stop^>
echo.
echo     max    port 18086  all VRAM to the model
echo     mid    port 18087  desktop + browser + remote desktop
echo     light  port 18088  leaves room for light games
echo     stop              stop the model
echo.
exit /b 1
