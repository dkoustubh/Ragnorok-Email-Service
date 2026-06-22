@echo off
title Start Central Server on 192.168.11.86
echo =================================================================
echo         STARTING CENTRAL EMAIL SERVICE ON 192.168.11.86
echo =================================================================
echo [Ragnarok] Connecting to remote server to start services...
echo [INFO] Please enter password '1234' when prompted.
echo.

ssh -t -o StrictHostKeyChecking=no ats@192.168.11.86 "cd /home/ats/Ragnarok-Email-Service/central-server && docker-compose down --remove-orphans && docker-compose up --build -d && echo. && echo --- Running Containers --- && docker ps --format 'table {{.ID}}\t{{.Names}}\t{{.Status}}' && echo. && read -p 'Press Enter to close remote session...'"

echo.
echo =================================================================
pause
