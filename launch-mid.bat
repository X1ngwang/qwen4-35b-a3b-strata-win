@echo off
chcp 65001 >nul
title Strata Qwen4 - MID
cd /d "%~dp0"
call "%~dp0strata-tier.bat" mid
echo.
pause
