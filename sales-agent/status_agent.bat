@echo off
title Status of Ragnarok Background Agent
cd /d "%~dp0"
echo [Ragnarok] Checking Sales Agent status...
powershell -Command "$p = Get-CimInstance Win32_Process -Filter \"CommandLine like '%%main.py%%'\"; if ($p) { Write-Host '● Sales Agent is RUNNING (PID:' ($p | Foreach-Object { $_.ProcessId } | Out-String).Trim() ')' -ForegroundColor Green } else { Write-Host '● Sales Agent is STOPPED' -ForegroundColor Red }"
pause
