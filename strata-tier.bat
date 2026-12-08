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

rem All three tiers share ONE port and ONE model name, so clients
rem (Harness etc.) see a single provider instead of three.
set "NAME=%~1"
set "PORT=18086"

set "CFG=%PROFILES%\run-q4-256k-%NAME%.json"
if not exist "%CFG%" (
  echo [x] Config not found: %CFG%
  echo     Run first:  python configure.py
  goto :usage
)

echo [1/2] stopping any running model ...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'strata.exe' -or ($_.Name -eq 'python.exe' -and $_.CommandLine -match 'server.py') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
ping -n 7 127.0.0.1 >nul

echo [2/2] starting profile "%NAME%" on port %PORT% ...
echo       first minute loads experts into RAM; the PC may stutter - normal.
echo       URL when ready: http://127.0.0.1:%PORT%/
echo.
"%T%\python\python.exe" -u "%T%\serve\server.py" --engine strata --config "%CFG%" --host 127.0.0.1 --port %PORT%
echo.
echo [the model stopped - this window can be closed]
exit /b 0

:stop
echo stopping ...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$p = Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'strata.exe' -or ($_.Name -eq 'python.exe' -and $_.CommandLine -match 'server.py') }; if ($p) { $p | ForEach-Object { Write-Output ('  killing pid ' + $_.ProcessId + ' ' + $_.Name); Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue } } else { Write-Output '  (nothing was running)' }"
ping -n 6 127.0.0.1 >nul
echo.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$left = Get-Process -Name strata -ErrorAction SilentlyContinue; if ($left) { Write-Output '  [!] STILL RUNNING:'; $left | ForEach-Object { Write-Output ('      pid ' + $_.Id) } } else { Write-Output '  [ok] stopped, no strata process left' }"
echo.
echo done.
exit /b 0

:usage
echo.
echo   Usage:  strata-tier.bat ^<max^|mid^|light^|stop^>
echo.
echo     max    all VRAM to the model
echo     mid    desktop + browser + remote desktop
echo     light  leaves room for light games
echo     stop   stop the model
echo.
echo   All tiers listen on port 18086 with model name
echo   Qwen4-35B-A3B-UD-IQ4_XS-256K  (one provider in your client).
echo.
exit /b 1
