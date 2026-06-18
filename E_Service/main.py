import time
import sys
import os
import re
import threading
import requests
import sqlite3
from pathlib import Path
from repository import init_db, is_processed, mark_processed
from outlook_client import upload_email_to_api, get_outlook_inbox, check_email_exists_on_server, is_outlook_running
import settings

# Enable ANSI codes on Windows
if sys.platform == "win32":
    os.system("color")

# TUI Style Codes
RESET = "\033[0m"
BOLD = "\033[1m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
CYAN = "\033[96m"
BLUE = "\033[94m"
WHITE = "\033[97m"
DARK_GRAY = "\033[90m"

# Global states & timestamps
start_time = time.time()
start_time_str = time.strftime("%H:%M:%S")

server_stats = {
    "total_emails": "Connecting...",
    "emails_today": "Connecting...",
    "total_attachments": "Connecting..."
}
latest_email_info = {
    "subject": "None",
    "sender": "None",
    "date": "None",
    "status": "No email processed yet"
}
steps_status = [None] * 7  # Init, Env, DB, Outlook, Ping, Queue, Active

def get_uptime_str():
    """Calculate elapsed uptime formatted as hours, minutes, and seconds."""
    elapsed = int(time.time() - start_time)
    hours = elapsed // 3600
    minutes = (elapsed % 3600) // 60
    seconds = elapsed % 60
    return f"{hours:02d}h {minutes:02d}m {seconds:02d}s"

def stats_poller_loop():
    """Background loop to fetch metrics from the central server stats endpoint."""
    url = settings.API_INGEST_URL.replace("/emails/submit", "/stats")
    while True:
        try:
            res = requests.get(url, timeout=3)
            if res.status_code == 200:
                data = res.json()
                server_stats["total_emails"] = data.get("total_emails", 0)
                server_stats["emails_today"] = data.get("emails_today", 0)
                server_stats["total_attachments"] = data.get("total_attachments", 0)
            else:
                for k in server_stats:
                    server_stats[k] = "Server Error"
        except Exception:
            for k in server_stats:
                server_stats[k] = "Offline"
        time.sleep(10)

def load_latest_email_from_db():
    """Read the latest email processed from local SQLite DB on startup."""
    try:
        conn = sqlite3.connect(str(settings.DB_PATH))
        cur = conn.cursor()
        cur.execute("SELECT subject, sender, processed_at, forwarded FROM processed_emails ORDER BY id DESC LIMIT 1")
        row = cur.fetchone()
        cur.close()
        conn.close()
        if row:
            status = "UPLOADED SUCCESS" if row[3] == 1 else "FAILED / RETRYING"
            latest_email_info["subject"] = row[0]
            latest_email_info["sender"] = row[1]
            latest_email_info["date"] = row[2]
            latest_email_info["status"] = status
    except Exception:
        pass

def update_status_steps(is_running=True):
    """Diagnose local and remote systems to update the 7-step timeline."""
    if not is_running:
        for i in range(7):
            steps_status[i] = False
        return

    # Step 1: Init (Service started)
    steps_status[0] = True
    
    # Step 2: Env config loaded
    if settings.MONITORED_EMAIL and settings.API_INGEST_URL:
        steps_status[1] = True
    else:
        steps_status[1] = False
        
    # Step 3: Local DB linked
    try:
        init_db()
        steps_status[2] = True
    except Exception:
        steps_status[2] = False
        
    # Step 4: Outlook linked
    try:
        inbox = get_outlook_inbox()
        if inbox:
            steps_status[3] = True
        else:
            steps_status[3] = False
    except Exception:
        steps_status[3] = False
        
    # Step 5: Central Server Ping
    try:
        url = settings.API_INGEST_URL.replace("/emails/submit", "/health")
        res = requests.get(url, timeout=2)
        if res.status_code == 200:
            steps_status[4] = True
        else:
            steps_status[4] = False
    except Exception:
        steps_status[4] = False
        
    # Step 6: Queue active (RabbitMQ via API)
    if steps_status[4] is True:
        steps_status[5] = True
    else:
        steps_status[5] = False
        
    # Step 7: Active Monitoring
    if all(steps_status[0:6]):
        steps_status[6] = True
    else:
        steps_status[6] = False

def render_timeline():
    """Render the 7-step timeline aligned using terminal graphics."""
    nodes = []
    for idx, status in enumerate(steps_status):
        num = idx + 1
        if status is True:
            nodes.append(f"{GREEN}({num}){RESET}")
        elif status is False:
            nodes.append(f"{RED}({num}){RESET}")
        else:
            nodes.append(f"{DARK_GRAY}({num}){RESET}")
            
    lines = []
    for i in range(6):
        s1 = steps_status[i]
        s2 = steps_status[i+1]
        if s1 is True and s2 is True:
            lines.append(f"{GREEN}───{RESET}")
        elif s1 is False or s2 is False:
            lines.append(f"{RED}───{RESET}")
        else:
            lines.append(f"{DARK_GRAY}───{RESET}")
            
    timeline_str = f"  {nodes[0]}{lines[0]}{nodes[1]}{lines[1]}{nodes[2]}{lines[2]}{nodes[3]}{lines[3]}{nodes[4]}{lines[4]}{nodes[5]}{lines[5]}{nodes[6]}"
    labels_str = f"  {WHITE}Init  Env   DB  Outlook Ping  Queue Active{RESET}"
    
    print(f"\n{BOLD}{WHITE}--- Service Status Timeline ---{RESET}")
    print(timeline_str)
    print(labels_str)
    print()

def print_tui_header(monitored_email, server_url, interval):
    """Clear screen and render the styled header board with Uptime & Last Started."""
    sys.stdout.write("\033[H\033[2J")
    sys.stdout.flush()
    
    uptime_str = get_uptime_str()
    
    # Truncate values to fit the dual column TUI header box
    email_trunc = monitored_email if len(monitored_email) <= 22 else monitored_email[:19] + "..."
    server_trunc = server_url if len(server_url) <= 22 else server_url[:19] + "..."
    interval_str = f"{interval}s (Poll)"
    
    status_text = "RUNNING" if steps_status[6] else "OFFLINE"
    status_color = GREEN if steps_status[6] else RED
    
    print(f"{CYAN}{BOLD}┌────────────────────────────────────────────────────────┐{RESET}")
    print(f"{CYAN}{BOLD}│{RESET}             {BOLD}{WHITE}E_SERVICE OUTLOOK EMAIL DAEMON             {RESET}{CYAN}{BOLD}│{RESET}")
    print(f"{CYAN}{BOLD}├────────────────────────────────────────────────────────┤{RESET}")
    print(f"{CYAN}{BOLD}│{RESET}  {BOLD}Monitored:{RESET} {GREEN}{email_trunc:<22}{RESET}  {BOLD}Started:{RESET} {YELLOW}{start_time_str:<8}{RESET}  {CYAN}{BOLD}│{RESET}")
    print(f"{CYAN}{BOLD}│{RESET}  {BOLD}Server   :{RESET} {YELLOW}{server_trunc:<22}{RESET}  {BOLD}Uptime :{RESET} {YELLOW}{uptime_str:<8}{RESET}  {CYAN}{BOLD}│{RESET}")
    print(f"{CYAN}{BOLD}│{RESET}  {BOLD}Interval :{RESET} {CYAN}{interval_str:<22}{RESET}  {BOLD}Status :{RESET} {status_color}{status_text:<8}{RESET}  {CYAN}{BOLD}│{RESET}")
    print(f"{CYAN}{BOLD}└────────────────────────────────────────────────────────┘{RESET}")

def print_tui_metrics():
    """Print database statistics block and latest processed email card."""
    total = server_stats.get("total_emails", "Offline")
    today = server_stats.get("emails_today", "Offline")
    attachments = server_stats.get("total_attachments", "Offline")
    
    print(f"{BLUE}{BOLD}┌── Central Server Statistics ───────────────────────────┐{RESET}")
    print(f"{BLUE}{BOLD}│{RESET}  Total Ingested Mails : {GREEN}{str(total):<31}{RESET}{BLUE}{BOLD}│{RESET}")
    print(f"{BLUE}{BOLD}│{RESET}  New Emails Today     : {GREEN}{str(today):<31}{RESET}{BLUE}{BOLD}│{RESET}")
    print(f"{BLUE}{BOLD}│{RESET}  Total Attachments    : {GREEN}{str(attachments):<31}{RESET}{BLUE}{BOLD}│{RESET}")
    print(f"{BLUE}{BOLD}└─── ─── ─── ─── ─── ─── ─── ─── ─── ─── ─── ─── ─── ───┘{RESET}")
    print()
    
    subj = latest_email_info.get("subject", "None")
    send = latest_email_info.get("sender", "None")
    recv = latest_email_info.get("date", "None")
    stat = latest_email_info.get("status", "No email processed yet")
    
    # Truncate to prevent layout overflow
    if len(subj) > 44: subj = subj[:41] + "..."
    if len(send) > 44: send = send[:41] + "..."
    if len(recv) > 44: recv = recv[:41] + "..."
    
    print(f"{CYAN}{BOLD}┌── Latest Processed Email ──────────────────────────────┐{RESET}")
    print(f"{CYAN}{BOLD}│{RESET}  Subject : {WHITE}{subj:<44}{RESET}{CYAN}{BOLD}│{RESET}")
    print(f"{CYAN}{BOLD}│{RESET}  Sender  : {WHITE}{send:<44}{RESET}{CYAN}{BOLD}│{RESET}")
    print(f"{CYAN}{BOLD}│{RESET}  Received: {WHITE}{recv:<44}{RESET}{CYAN}{BOLD}│{RESET}")
    status_color = GREEN if "SUCCESS" in stat.upper() or "UPLOADED" in stat.upper() else RED
    print(f"{CYAN}{BOLD}│{RESET}  Status  : {status_color}{stat:<44}{RESET}{CYAN}{BOLD}│{RESET}")
    print(f"{CYAN}{BOLD}└────────────────────────────────────────────────────────┘{RESET}")

def log_info(message):
    timestamp = time.strftime("%H:%M:%S")
    print(f"{DARK_GRAY}[{timestamp}]{RESET} {CYAN}●{RESET} {message}")

def log_success(message):
    timestamp = time.strftime("%H:%M:%S")
    print(f"{DARK_GRAY}[{timestamp}]{RESET} {GREEN}● {message}{RESET}")

def log_warn(message):
    timestamp = time.strftime("%H:%M:%S")
    print(f"{DARK_GRAY}[{timestamp}]{RESET} {YELLOW}● {message}{RESET}")

def log_error(message):
    timestamp = time.strftime("%H:%M:%S")
    print(f"{DARK_GRAY}[{timestamp}]{RESET} {RED}● {message}{RESET}")

def run_countdown(seconds):
    """Sleep and display a dynamic countdown progress bar on the same console line."""
    for i in range(seconds, 0, -1):
        # Update diagnostic steps and redrawing header to update uptime counter dynamically
        update_status_steps(True)
        print_tui_header(settings.MONITORED_EMAIL, settings.API_INGEST_URL, settings.CHECK_INTERVAL_SECONDS)
        render_timeline()
        print_tui_metrics()
        print(f"{BOLD}{WHITE}--- Live Activity Log ---{RESET}")
        
        bar_len = 15
        filled = int((seconds - i) / seconds * bar_len)
        bar = "█" * filled + "░" * (bar_len - filled)
        sys.stdout.write(f"\r{DARK_GRAY}[{time.strftime('%H:%M:%S')}]{RESET} {YELLOW}⏳ Next check in {i:2d}s [{bar}]{RESET}")
        sys.stdout.flush()
        time.sleep(1)
    sys.stdout.write("\r" + " " * 80 + "\r")
    sys.stdout.flush()

def setup_monitored_email():
    """Ensure MONITORED_EMAIL is configured, prompt user if missing."""
    if settings.MONITORED_EMAIL and settings.MONITORED_EMAIL.strip():
        return settings.MONITORED_EMAIL

    print(f"{CYAN}{BOLD}========================================================={RESET}")
    print(f"              {BOLD}{WHITE}OUTLOOK INGEST AGENT: SETUP{RESET}                ")
    print(f"{CYAN}{BOLD}========================================================={RESET}")
    print("Please enter your corporate Outlook email address.")
    print("This is the account that the agent will monitor.")
    print("---------------------------------------------------------")
    
    while True:
        email = input(f"» {BOLD}Monitored Email Address:{RESET} ").strip()
        if re.match(r"[^@]+@[^@]+\.[^@]+", email):
            break
        print(f"{RED}[ERROR] Invalid email format. Please try again (e.g., user@company.com).{RESET}")

    # Update settings in memory
    settings.MONITORED_EMAIL = email

    # Save to .env file
    env_path = Path(__file__).resolve().parent / ".env"
    lines = []
    has_email_line = False
    
    if env_path.exists():
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip().startswith("MONITORED_EMAIL="):
                    lines.append(f"MONITORED_EMAIL={email}\n")
                    has_email_line = True
                else:
                    lines.append(line)

    if not has_email_line:
        lines.append(f"MONITORED_EMAIL={email}\n")

    with open(env_path, "w", encoding="utf-8") as f:
        f.writelines(lines)

    print(f"\n{GREEN}[SUCCESS] Monitored email saved to .env: {email}{RESET}\n")
    time.sleep(2)
    return email

def main():
    # 1. Run dynamic setup if email is missing
    setup_monitored_email()

    # 2. Pre-populate TUI elements from previous run
    load_latest_email_from_db()
    update_status_steps(True)
    
    # 3. Start asynchronous stats poller thread
    t = threading.Thread(target=stats_poller_loop, daemon=True)
    t.start()
    
    # 4. Initial TUI Render
    print_tui_header(settings.MONITORED_EMAIL, settings.API_INGEST_URL, settings.CHECK_INTERVAL_SECONDS)
    render_timeline()
    print_tui_metrics()
    print(f"{BOLD}{WHITE}--- Live Activity Log ---{RESET}")
    log_info("Outlook sync daemon started. Monitoring...")

    while True:
        try:
            # Check if Outlook was closed manually
            if not is_outlook_running():
                steps_status[3] = False
                steps_status[6] = False
                print_tui_header(settings.MONITORED_EMAIL, settings.API_INGEST_URL, settings.CHECK_INTERVAL_SECONDS)
                render_timeline()
                print_tui_metrics()
                print(f"{BOLD}{WHITE}--- Live Activity Log ---{RESET}")
                log_error("Outlook was closed manually by the user.")
                log_warn("To continue, please open Outlook first, then restart this run_agent service.")
                time.sleep(5)
                sys.exit(1)

            # Refresh system diagnostic step statuses
            update_status_steps(True)
            
            # Re-draw the entire header, timeline, and metrics blocks to keep it clean
            print_tui_header(settings.MONITORED_EMAIL, settings.API_INGEST_URL, settings.CHECK_INTERVAL_SECONDS)
            render_timeline()
            print_tui_metrics()
            print(f"{BOLD}{WHITE}--- Live Activity Log ---{RESET}")
            
            inbox = get_outlook_inbox()
            messages = inbox.Items
            messages.Sort("[ReceivedTime]", True)
            
            count = messages.Count
            processed_count = 0
            
            # Scan latest 50 emails
            for i in range(min(count, 50)):
                try:
                    mail = messages.Item(i + 1)
                    entry_id = mail.EntryID
                    
                    if is_processed(entry_id):
                        continue
                        
                    # Pre-check on the remote central server to avoid duplicate uploads
                    if check_email_exists_on_server(entry_id):
                        mark_processed(entry_id, mail.Subject, mail.SenderEmailAddress or mail.SenderName, True)
                        continue
                        
                    log_info(f"Processing email: '{mail.Subject}' from {mail.SenderName}")
                    success = upload_email_to_api(mail)
                    mark_processed(entry_id, mail.Subject, mail.SenderEmailAddress or mail.SenderName, success)
                    
                    # Update latest processed email card
                    latest_email_info["subject"] = mail.Subject
                    latest_email_info["sender"] = f"{mail.SenderName} <{mail.SenderEmailAddress}>"
                    latest_email_info["date"] = str(mail.ReceivedTime)
                    latest_email_info["status"] = "UPLOADED SUCCESS" if success else "FAILED / RETRY"
                    
                    # Force redrawing statistics & details box
                    print_tui_header(settings.MONITORED_EMAIL, settings.API_INGEST_URL, settings.CHECK_INTERVAL_SECONDS)
                    render_timeline()
                    print_tui_metrics()
                    print(f"{BOLD}{WHITE}--- Live Activity Log ---{RESET}")
                    
                    if success:
                        log_success(f"Uploaded: '{mail.Subject}'")
                        processed_count += 1
                    else:
                        log_error(f"Failed to upload: '{mail.Subject}'")
                        
                except Exception as e:
                    log_warn(f"Error reading email item {i}: {e}")
                    
            if processed_count > 0:
                log_success(f"Scan cycle complete. Ingested {processed_count} new emails.")
                
        except KeyboardInterrupt:
            update_status_steps(False)
            print_tui_header(settings.MONITORED_EMAIL, settings.API_INGEST_URL, settings.CHECK_INTERVAL_SECONDS)
            render_timeline()
            print_tui_metrics()
            print(f"\n{RED}[INFO] Exiting E_Service daemon gracefully.{RESET}")
            sys.exit(0)
        except Exception as e:
            log_error(f"Error in scan loop: {e}")
            
        run_countdown(settings.CHECK_INTERVAL_SECONDS)

if __name__ == "__main__":
    main()
