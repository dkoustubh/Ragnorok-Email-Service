import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
try:
    print("Connecting to remote server 192.168.11.86...")
    ssh.connect("192.168.11.86", username="ats", password="1234")
    
    print("\n--- Searching for atharva in ALL Docker logs ---")
    containers = ["central-server-worker-1", "central-server-web-1", "ragnarok_nginx"]
    for c in containers:
        print(f"Container: {c}")
        stdin, stdout, stderr = ssh.exec_command(f"docker logs {c} 2>&1 | grep -iE 'atharva|talaghatti'")
        print(stdout.read().decode())
        
    ssh.close()
except Exception as e:
    print(f"Error: {e}")
