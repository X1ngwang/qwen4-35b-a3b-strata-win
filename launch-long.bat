@echo off
chcp 65001 >nul
title Strata Qwen4 - LONG
cd /d "%~dp0"
call "%~dp0strata-tier.bat" long
echo.
pause
