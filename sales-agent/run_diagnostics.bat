@echo off
title Ragnarok Outlook Diagnostic Tool
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment (venv) not found.
    echo Please run run_agent.bat first to set up the environment and install dependencies.
    pause
    exit /b 1
)

echo Running Outlook Diagnostics...
venv\Scripts\python diagnose_outlook.py
