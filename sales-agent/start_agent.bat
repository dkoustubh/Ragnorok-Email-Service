@echo off
title Start Ragnarok Background Agent
cd /d "%~dp0"
echo [Ragnarok] Launching Sales Agent in the background...
wscript.exe run_agent_hidden.vbs
echo [Ragnarok] Agent launched. Checking status...
timeout /t 3 /nobreak >nul
call status_agent.bat
