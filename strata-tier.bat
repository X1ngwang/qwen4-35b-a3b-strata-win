@echo off
setlocal
set "T=C:\Users\X1ngWang\AppData\Local\Strata\terminal\0.1.77"
set "PYTHONPATH=%T%"

if "%1"=="" goto :usage
if /I "%1"=="stop" goto :stop

set "NAME=%1"
set "PORT=18086"
if /I "%NAME%"=="mid"   set "PORT=18087"
if /I "%NAME%"=="light" set "PORT=18088"
if /I "%NAME%"=="max"   set "PORT=18086"
if /I "%NAME%"=="full"  set "PORT=18086"

set "CFG=E:\stratra\profiles\run-q4-256k-%NAME%.json"
if not exist "%CFG%" goto :usage

echo [1/2] stopping any running model ...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'strata.exe' -or ($_.Name -eq 'python.exe' -and $_.CommandLine -match 'server.py') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
timeout /t 6 /nobreak >nul

echo [2/2] starting profile "%NAME%" on port %PORT% ...
echo       (the first minute loads experts into RAM; the PC may stutter - normal)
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
echo     max    port 18086  all VRAM to the model, nothing else guaranteed
echo     mid    port 18087  desktop + browser + Sunflower remote desktop
echo     light  port 18088  leaves room for Arknights / light games
echo     stop              stop the model
echo.
exit /b 1
