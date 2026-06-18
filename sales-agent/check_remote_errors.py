import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
try:
    print("Connecting to remote server 192.168.11.86...")
    ssh.connect("192.168.11.86", username="ats", password="1234")
    
    print("\n--- Web Container Logs (last 50 lines) ---")
    stdin, stdout, stderr = ssh.exec_command("docker logs --tail 50 central-server-web-1")
    print(stdout.read().decode())
    print(stderr.read().decode())
    
    print("\n--- Worker Container Logs (last 50 lines) ---")
    stdin, stdout, stderr = ssh.exec_command("docker logs --tail 50 central-server-worker-1")
    print(stdout.read().decode())
    print(stderr.read().decode())
    
    ssh.close()
except Exception as e:
    print(f"Error: {e}")
