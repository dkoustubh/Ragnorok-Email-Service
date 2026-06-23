@echo off
title Stop Ragnarok Background Agent
cd /d "%~dp0"
echo [Ragnarok] Stopping background Sales Agent...
powershell -Command "Get-CimInstance Win32_Process -Filter \"CommandLine like '%%main.py%%'\" | Foreach-Object { Stop-Process $_.ProcessId -Force; Write-Host 'Stopped process ID' $_.ProcessId }"
echo [Ragnarok] Background Sales Agent has been stopped.
pause
