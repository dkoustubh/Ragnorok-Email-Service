@echo off
title Ragnarok Sales Agent Compiler
cd /d "%~dp0"

echo =============================================================
echo             RAGNAROK SALES AGENT COMPILER
echo =============================================================
echo [Ragnarok] Verifying environment and python command...
python -c "import sys" >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed, or not added to your PATH, or is a broken redirector.
    echo Please install Python 3.10+ and select the "Add Python to PATH" option during setup.
    pause
    exit /b 1
)

echo [Ragnarok] Installing/updating required build libraries...
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install pyinstaller

echo.
echo [Ragnarok] Compiling main.py into standalone executable 'sales-agent.exe'...
echo [Ragnarok] Applying custom application icon: icon.ico...
echo.

:: Clean old build artifacts if exist
if exist "dist" rd /s /q dist
if exist "build" rd /s /q build
if exist "sales-agent.spec" del /q sales-agent.spec

:: Compile using PyInstaller with the generated custom icon
pyinstaller --onefile --icon=icon.ico --name=sales-agent main.py

if exist "dist\sales-agent.exe" (
    echo.
    echo =============================================================
    echo ✔ COMPILATION SUCCESSFUL!
    echo =============================================================
    echo [Ragnarok] Standalone executable created in 'dist' directory.
    echo [Ragnarok] Copying executable to the root directory for easy access...
    copy dist\sales-agent.exe .\sales-agent.exe /Y
    echo.
    echo [Ragnarok] Done! You can now send 'sales-agent.exe' to your team on Teams.
    echo.
) else (
    echo.
    echo [ERROR] Compilation failed: dist\sales-agent.exe was not found.
    echo Please check the log messages above.
    echo.
)


pause
