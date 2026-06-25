"""macOS Sales Agent — Monitors Outlook for Mac (Legacy Mode) using AppleScript, triggers RFQ detection, and uploads to Central Server."""
import os
import sys
import time
import subprocess
import tempfile
import requests
from pathlib import Path
from dotenv import load_dotenv
from loguru import logger

# Configure paths
BASE_DIR = Path(__file__).resolve().parent
sys.path.append(str(BASE_DIR))
load_dotenv(BASE_DIR / ".env")

import config.settings as settings
from database.repository import init_db, is_processed, mark_processed
from services.rfq_detector import is_rfq_email

# Configure Logger
logger.remove()
logger.add(
    BASE_DIR / "logs" / "mac_agent_{time}.log",
    rotation="10 MB",
    retention="30 days",
    level="DEBUG",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}"
)


def run_applescript(script: str) -> str:
    """Execute an AppleScript and return stdout."""
    res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if res.returncode != 0:
        raise Exception(f"AppleScript failed: {res.stderr.strip()}")
    return res.stdout.strip()


def get_recent_emails() -> list[dict]:
    """Retrieve metadata of the latest 50 inbox emails from Outlook via AppleScript."""
    monitored_email = settings.MONITORED_EMAIL.strip().lower()
    
    applescript = """
    tell application "Microsoft Outlook"
        try
            set exAccs to every exchange account
            if (count of exAccs) is 0 then
                return "ERROR|No Exchange accounts found."
            end if
            
            set targetAcc to ""
            set monitoredEmail to "{monitored_email}"
            
            if monitoredEmail is not "" then
                repeat with acc in exAccs
                    set accEmail to email address of acc
                    if accEmail contains monitoredEmail then
                        set targetAcc to acc
                        exit repeat
                    end if
                end repeat
            end if
            
            if targetAcc is "" then
                set targetAcc to item 1 of exAccs
            end if
            
            set mailFolder to folder "Inbox" of targetAcc
            set msgList to every message of mailFolder
            set totalCount to count of msgList
            if totalCount is 0 then
                return ""
            end if
            
            set maxIdx to 50
            if totalCount < maxIdx then set maxIdx to totalCount
            
            set outputText to ""
            repeat with i from 1 to maxIdx
                set msg to item i of msgList
                set msgId to id of msg
                set msgSub to subject of msg
                set msgSender to sender of msg
                set msgAddr to address of msgSender
                set msgName to name of msgSender
                set msgDate to time received of msg
                set y to (year of msgDate) as integer
                set m to (month of msgDate) as integer
                set d to (day of msgDate) as integer
                set t to time of msgDate
                set hh to (t div 3600)
                set mm to (t mod 3600) div 60
                set ss to (t mod 60)
                
                set mStr to m as string
                if (count of mStr) is 1 then set mStr to "0" & mStr
                set dStr to d as string
                if (count of dStr) is 1 then set dStr to "0" & dStr
                set hhStr to hh as string
                if (count of hhStr) is 1 then set hhStr to "0" & hhStr
                set mmStr to mm as string
                if (count of mmStr) is 1 then set mmStr to "0" & mmStr
                set ssStr to ss as string
                if (count of ssStr) is 1 then set ssStr to "0" & ssStr
                
                set msgDateStr to (y as string) & "-" & mStr & "-" & dStr & " " & hhStr & ":" & mmStr & ":" & ssStr
                
                set outputText to outputText & msgId & "||" & msgSub & "||" & msgName & " <" & msgAddr & ">||" & msgDateStr & "\n"
            end repeat
            return outputText
        on error errMsg
            return "ERROR|" & errMsg
        end try
    end tell
    """
    out = run_applescript(applescript.replace("{monitored_email}", monitored_email))
    if out.startswith("ERROR"):
        logger.error(f"Outlook AppleScript error: {out}")
        return []
        
    emails = []
    for line in out.split("\n"):
        if not line.strip():
            continue
        parts = line.split("||")
        if len(parts) >= 4:
            emails.append({
                "id": parts[0],
                "subject": parts[1],
                "sender": parts[2],
                "date": parts[3]
            })
    return emails


def fetch_email_body(msg_id: str) -> str:
    """Fetch the plain text body of a message from Outlook."""
    applescript = f"""
    tell application "Microsoft Outlook"
        try
            set msg to message id {msg_id}
            return plain text content of msg
        on error
            return ""
        end try
    end tell
    """
    return run_applescript(applescript)


def download_attachments_applescript(msg_id: str, temp_dir: str) -> list[str]:
    """Save all attachments of an Outlook message to a temporary directory."""
    applescript = f"""
    tell application "Microsoft Outlook"
        try
            set msg to message id {msg_id}
            set attList to every attachment of msg
            set savedFiles to {{}}
            
            repeat with att in attList
                set attName to name of att
                set posixPath to "{temp_dir}/" & attName
                save att in POSIX file posixPath
                copy posixPath to end of savedFiles
            end repeat
            return "SUCCESS"
        on error errMsg
            return "ERROR|" & errMsg
        end try
    end tell
    """
    out = run_applescript(applescript)
    if out.startswith("ERROR"):
        logger.error(f"Failed to download attachments for message {msg_id}: {out}")
        return []
    return os.listdir(temp_dir)


# ANSI Colors
GREEN = "\033[32m"
RED = "\033[31m"
YELLOW = "\033[33m"
RESET = "\033[0m"


def process_and_upload(email_meta: dict) -> bool:
    """Fetch details, detect RFQ, and upload to the Ragnarok Database API."""
    import base64
    import re
    
    msg_id = email_meta["id"]
    subject = email_meta["subject"]
    sender = email_meta["sender"]
    date_str = email_meta["date"]
    
    body = fetch_email_body(msg_id)
    
    logger.info(f"Ingesting Email on Mac Outlook: {subject} from {sender}")
    print(f"{YELLOW}●{RESET} Found Email: '{subject}' from {sender}")
    
    # Parse sender into parts
    match = re.search(r'<(.+?)>', sender)
    sender_email = match.group(1) if match else sender
    sender_name = sender.split('<')[0].strip().strip('"') if '<' in sender else sender_email.split('@')[0]
    sender_domain = sender_email.split('@')[1] if '@' in sender_email else "Unknown"
    
    # Process attachments as base64
    documents = []
    uploaded = False
    with tempfile.TemporaryDirectory() as tmpdir:
        downloaded_filenames = download_attachments_applescript(msg_id, tmpdir)
        
        for fname in downloaded_filenames:
            fpath = os.path.join(tmpdir, fname)
            with open(fpath, "rb") as f:
                content = f.read()
            ext = os.path.splitext(fname)[1].lstrip(".") or "bin"
            documents.append({
                "document_base64": base64.b64encode(content).decode("utf-8"),
                "document_type": ext,
                "document_name": fname,
                "is_valid": True
            })
            
        # Submit JSON to Ragnarok Database API
        json_payload = {
            "client_name": sender_domain or sender_name,
            "client_emails": [sender_email],
            "user_name": settings.MONITORED_EMAIL.split("@")[0] if settings.MONITORED_EMAIL else "Sales User",
            "user_email": settings.MONITORED_EMAIL or "",
            "email_body_text": body or "",
            "signature": "",
            "documents": documents
        }
        
        try:
            res = requests.post(settings.API_INGEST_URL, json=json_payload, timeout=120)
            if res.status_code == 200:
                logger.info(f"Successfully uploaded to Ragnarok API: {subject}")
                print(f"{GREEN}●{RESET} Uploaded: '{subject}' to Ragnarok API.")
                uploaded = True
            else:
                logger.error(f"Ragnarok API failed with status {res.status_code}: {res.text}")
                print(f"{RED}●{RESET} Upload failed (HTTP {res.status_code})")
        except Exception as e:
            logger.error(f"Request to Ragnarok API failed: {e}")
            print(f"{RED}●{RESET} Connection to Ragnarok API failed: {e}")
            
    # Mark in deduplication database
    mark_processed(msg_id, subject, sender, forwarded=uploaded)
    return uploaded


def main():
    print("=========================================================")
    print("       RAGNAROK MAC AGENT DAEMON (OUTLOOK MAC RULES)     ")
    print("=========================================================")
    print(f"Monitoring Outlook Inbox for Account: {settings.MONITORED_EMAIL}")
    print(f"Targeting Central Server Ingestion: {settings.API_INGEST_URL}")
    print("---------------------------------------------------------")
    
    init_db()
    print("Deduplication Database Initialized.")
    print("Background daemon started. Press Ctrl+C to exit.\n")
    
    while True:
        try:
            recent_emails = get_recent_emails()
            new_rfqs = 0
            
            for email_meta in recent_emails:
                if not is_processed(email_meta["id"]):
                    if process_and_upload(email_meta):
                        new_rfqs += 1
                        
            if new_rfqs > 0:
                print(f"[{time.strftime('%H:%M:%S')}] Scan complete. Processed {new_rfqs} new RFQ emails.")
                
        except KeyboardInterrupt:
            print("\nExiting Mac Agent daemon gracefully.")
            sys.exit(0)
        except Exception as e:
            logger.error(f"Error in execution loop: {e}")
            print(f"🔴 Loop error: {e}")
            
        time.sleep(settings.CHECK_INTERVAL)


if __name__ == "__main__":
    main()
