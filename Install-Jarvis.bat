@echo off
title Install Jarvis
echo Installing Jarvis. This can take a few minutes the first time.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
echo.
pause
