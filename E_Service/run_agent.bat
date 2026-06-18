@echo off
title E_Service - Lightweight Outlook Email Ingest Agent
cd /d %~dp0

:: 1. Check if Python is in PATH
python --version >nul 2>&1
if %errorlevel% equ 0 (
    set "PY_CMD=python"
    goto :create_venv
)

:: 2. Check if Python is in AppData Local Programs folder
set "USER_PY=%USERPROFILE%\AppData\Local\Programs\Python\Python311\python.exe"
if exist "%USER_PY%" (
    set "PY_CMD=%USER_PY%"
    goto :create_venv
)

:: 3. Download and Install Python
echo [INFO] Python not found on system. Preparing automatic silent installation...
echo Downloading Python installer from python.org...

powershell -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; (New-Object System.Net.WebClient).DownloadFile('https://www.python.org/ftp/python/3.11.4/python-3.11.4-amd64.exe', 'python_installer.exe')"
if %errorlevel% neq 0 (
    echo [ERROR] Failed to download Python installer. Please check your internet connection.
    pause
    exit /b
)

echo Installing Python 3.11 silently (this may take a minute)...
start /wait python_installer.exe /quiet PrependPath=1 InstallAllUsers=0
if exist python_installer.exe del python_installer.exe

:: Verify installation
if exist "%USER_PY%" (
    set "PY_CMD=%USER_PY%"
    echo [SUCCESS] Python successfully installed locally!
    goto :create_venv
)

echo [ERROR] Python installation completed but python.exe was not found at:
echo %USER_PY%
echo Please install Python 3.10+ manually from https://python.org.
pause
exit /b

:create_venv
:: 4. Create virtual environment if it does not exist fully
if exist venv\Scripts\python.exe goto :install_deps

echo Creating Python Virtual Environment (venv)...
"%PY_CMD%" -m venv venv
if %errorlevel% neq 0 (
    echo [ERROR] Failed to create virtual environment.
    pause
    exit /b
)

:install_deps
:: 5. Install dependencies
echo Upgrading pip and installing dependencies...
call venv\Scripts\python.exe -m pip install --upgrade pip
if %errorlevel% neq 0 (
    echo [WARNING] Failed to upgrade pip. Proceeding with dependency installation...
)

call venv\Scripts\python.exe -m pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo [ERROR] Dependency installation failed.
    pause
    exit /b
)

:: 6. Reset database if flag is passed
if "%1"=="--reset" (
    echo Resetting local processed emails database...
    if exist processed.db del processed.db
    if exist processed.db-shm del processed.db-shm
    if exist processed.db-wal del processed.db-wal
)

:: 7. Run Agent
echo Starting E_Service daemon...
call venv\Scripts\python.exe main.py
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] The agent crashed or exited with an error.
    pause
)
