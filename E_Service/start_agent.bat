@echo off
title Start Ragnarok Background Agent
cd /d "%~dp0"

echo [Ragnarok] Stopping any existing instances first...
powershell -Command "Get-CimInstance Win32_Process -Filter \"CommandLine like '%%main.py%%'\" | Foreach-Object { Stop-Process $_.ProcessId -Force }" >nul 2>&1

echo [Ragnarok] Launching Sales Agent in the background...
wscript.exe run_agent_hidden.vbs
echo [Ragnarok] Agent launched. Checking status...
timeout /t 3 /nobreak >nul
call status_agent.bat

