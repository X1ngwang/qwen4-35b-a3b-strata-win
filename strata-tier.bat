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
if /I "%NAME%"=="long" set "CFG=%PROFILES%\run-q4-512k-long.json"
if not exist "%CFG%" (
  echo [x] Config not found: %CFG%
  echo     Run first:  python configure.py
  goto :usage
)

echo [1/2] stopping any running model ...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$k = @(Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'strata.exe' -or $_.Name -eq 'strata-vision.exe' -or ($_.Name -eq 'python.exe' -and $_.CommandLine -match 'server.py') }); if ($k.Count -eq 0) { Write-Output '       (nothing was running)' } else { foreach ($p in $k) { Write-Output ('       killing pid ' + $p.ProcessId + ' ' + $p.Name); Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue } }"
rem  Wait until the old engine's memory is really released. The new engine sizes its
rem  expert RAM budget from the commit that is free when it starts, and a fast restart
rem  can leave the old engine's commit charged (budget 0.2 GiB instead of 6+, decode 3x slower).
rem  Samples once a second and tolerates 0.05 GiB of jitter: the old version required two
rem  IDENTICAL readings 4 s apart, which a busy PC never produces, so it sat here for the
rem  full 120 s printing nothing - that is the "frozen window" the user saw. It also prints
rem  progress now, and says what it killed.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$deadline=(Get-Date).AddSeconds(150); $prev=-1.0; $c=0.0; $n=0; while((Get-Date) -lt $deadline){ $p=@(Get-Process strata -ErrorAction SilentlyContinue); $c=[math]::Round((Get-Counter '\Memory\Committed Bytes').CounterSamples[0].CookedValue/1GB,2); if($p.Count -eq 0 -and $prev -ge 0 -and [math]::Abs($c-$prev) -lt 0.05){ break }; $prev=$c; $n++; if([math]::Floor($n/3)*3 -eq $n){ Write-Output ('       waiting for memory: committed ' + $c + ' GiB, strata procs ' + $p.Count) }; Start-Sleep -Seconds 1 }; if((Get-Date) -ge $deadline){ Write-Output '       [!] memory did not settle in 150 s - the new engine may get a smaller expert budget' } else { Write-Output ('       committed memory settled at ' + $c + ' GiB') }"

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
echo   Usage:  strata-tier.bat ^<max^|mid^|light^|long^|stop^>
echo.
echo     max    all VRAM to the model
echo     mid    desktop + browser + remote desktop
echo     light  leaves room for light games
echo     long   512K long context (yarn rope scaling x2, K8V4), all experts in RAM
echo     stop   stop the model
echo.
echo   All tiers listen on port 18086 with model name
echo   Qwen4-35B-A3B-UD-IQ4_XS-256K-{MAX,MID,LIGHT}; long is ...-512K-LONG.
echo.
exit /b 1
