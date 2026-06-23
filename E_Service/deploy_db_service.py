import paramiko
import os

local_db_service = "/Users/admin/Desktop/Ragnarok Email Service/central-server/services/db_service.py"
remote_db_service = "/home/ats/Ragnarok-Email-Service/central-server/services/db_service.py"
local_routes = "/Users/admin/Desktop/Ragnarok Email Service/central-server/app/routes.py"
remote_routes = "/home/ats/Ragnarok-Email-Service/central-server/app/routes.py"

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
try:
    print("Connecting to remote server 192.168.11.86...")
    ssh.connect("192.168.11.86", username="ats", password="1234")
    
    sftp = ssh.open_sftp()
    print(f"Uploading {local_db_service} to {remote_db_service}...")
    sftp.put(local_db_service, remote_db_service)
    print(f"Uploading {local_routes} to {remote_routes}...")
    sftp.put(local_routes, remote_routes)
    sftp.close()
    print("Upload complete!")
    
    print("Rebuilding and restarting docker compose services on remote server...")
    # Change directory to the email service folder and run docker compose up -d --build with scaling and nginx restart
    cmd = "cd /home/ats/Ragnarok-Email-Service/central-server && docker compose up -d --build --scale web=2 --scale worker=2 && docker compose restart nginx"
    stdin, stdout, stderr = ssh.exec_command(cmd)
    
    # Wait for the command to finish and print output
    exit_status = stdout.channel.recv_exit_status()
    print("STDOUT:")
    print(stdout.read().decode())
    print("STDERR:")
    print(stderr.read().decode())
    print(f"Finished with exit code: {exit_status}")
    
    ssh.close()
except Exception as e:
    print(f"Error: {e}")
