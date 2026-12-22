@echo off
rem Double-click to start the Navigator demo: builds the web pages if needed, starts the server and
rem opens http://127.0.0.1:8000 in the browser. Close this window to stop the server.
title Business Licensing Navigator
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"
echo.
echo The Navigator has stopped. Press any key to close this window.
pause >nul
