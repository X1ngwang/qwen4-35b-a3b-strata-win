@echo off
chcp 65001 >nul
title Strata Qwen4 - STOP
cd /d "%~dp0"
call "%~dp0strata-tier.bat" stop
echo.
pause
