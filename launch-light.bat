@echo off
chcp 65001 >nul
title Strata Qwen4 - LIGHT
cd /d "%~dp0"
call "%~dp0strata-tier.bat" light
echo.
pause
