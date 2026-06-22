#!/bin/bash
title="Start Central Server on 192.168.11.86"
echo "================================================================="
echo "        STARTING CENTRAL EMAIL SERVICE ON 192.168.11.86          "
echo "================================================================="
echo "[Ragnarok] Connecting to remote server to start services..."

# Resolve sshpass location
SSHPASS_CMD=""
if command -v sshpass &> /dev/null; then
    SSHPASS_CMD="sshpass -p 1234 "
elif [ -f "/opt/homebrew/bin/sshpass" ]; then
    SSHPASS_CMD="/opt/homebrew/bin/sshpass -p 1234 "
fi

if [ -n "$SSHPASS_CMD" ]; then
    $SSHPASS_CMD ssh -o StrictHostKeyChecking=no ats@192.168.11.86 "cd /home/ats/Ragnarok-Email-Service/central-server && docker-compose down --remove-orphans && docker-compose up --build -d"
else
    echo "[INFO] sshpass not found. Connecting interactively (Please enter password '1234')..."
    ssh -t -o StrictHostKeyChecking=no ats@192.168.11.86 "cd /home/ats/Ragnarok-Email-Service/central-server && docker-compose down --remove-orphans && docker-compose up --build -d"
fi

echo ""
echo "[Ragnarok] Remote services started successfully! Active containers status:"
if [ -n "$SSHPASS_CMD" ]; then
    $SSHPASS_CMD ssh -o StrictHostKeyChecking=no ats@192.168.11.86 "docker ps --format 'table {{.ID}}\t{{.Names}}\t{{.Status}}' | grep -E 'central-server|nginx|rabbitmq'"
else
    ssh -o StrictHostKeyChecking=no ats@192.168.11.86 "docker ps --format 'table {{.ID}}\t{{.Names}}\t{{.Status}}' | grep -E 'central-server|nginx|rabbitmq'"
fi

echo "================================================================="
read -p "Press Enter to exit..."
