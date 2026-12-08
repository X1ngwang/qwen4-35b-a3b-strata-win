@echo off
chcp 65001 >nul
title Strata Qwen4 - MAX
cd /d "%~dp0"
call "%~dp0strata-tier.bat" max
echo.
pause
