import os
import sys
import tempfile
import requests
import settings

def check_email_exists_on_server(message_id: str) -> bool:
    """Check if the email already exists in the central server database."""
    try:
        check_url = settings.API_INGEST_URL.replace("/emails/submit", f"/emails/check/{message_id}")
        res = requests.get(check_url, timeout=5)
        if res.status_code == 200:
            return res.json().get("exists", False)
    except Exception:
        pass
    return False

def is_outlook_running() -> bool:
    """Check if outlook.exe process is running in Windows tasklist."""
    if sys.platform != "win32":
        # Cross-platform fallback for local testing
        return True
    import subprocess
    try:
        output = subprocess.check_output('tasklist /FI "IMAGENAME eq outlook.exe"', shell=True).decode('utf-8', errors='ignore')
        return "outlook.exe" in output.lower()
    except Exception:
        return False

def launch_outlook():
    """Attempt to launch the Outlook desktop application automatically."""
    if sys.platform != "win32":
        return
    import subprocess
    import time
    try:
        subprocess.Popen("start outlook", shell=True)
        time.sleep(8)  # Wait for Outlook profile loading
    except Exception:
        pass

def get_outlook_inbox():
    """Connect to Outlook MAPI and retrieve the target Inbox folder."""
    import pythoncom
    import win32com.client
    
    # 1. Verify Outlook is running, start if not
    if not is_outlook_running():
        launch_outlook()
        if not is_outlook_running():
            raise Exception("Outlook is not running. Please open the Outlook desktop app manually.")
            
    pythoncom.CoInitialize()
    try:
        outlook = win32com.client.Dispatch("Outlook.Application")
        namespace = outlook.GetNamespace("MAPI")
    except Exception as e:
        raise Exception(f"Failed to initialize Outlook MAPI: {e}")
        
    inbox = None
    monitored_email = settings.MONITORED_EMAIL.strip().lower()
    if monitored_email:
        for folder in namespace.Folders:
            if monitored_email in folder.Name.lower():
                try:
                    inbox = folder.Folders(settings.OUTLOOK_FOLDER)
                    break
                except Exception:
                    pass
    if inbox is None:
        try:
            inbox = namespace.GetDefaultFolder(6)  # olFolderInbox = 6
        except Exception as e:
            raise Exception(f"Failed to access Default Inbox: {e}")
    return inbox

def upload_email_to_api(mail_item) -> bool:
    """Upload email data and attachments to the central server ingestion API."""
    try:
        data = {
            "message_id": mail_item.EntryID,
            "sender": f"{mail_item.SenderName} <{mail_item.SenderEmailAddress}>",
            "subject": mail_item.Subject or "",
            "date": str(mail_item.ReceivedTime),
            "body": mail_item.Body or "",
            "recipient": settings.MONITORED_EMAIL,
        }

        files = []
        with tempfile.TemporaryDirectory() as tmpdir:
            for i in range(1, mail_item.Attachments.Count + 1):
                att = mail_item.Attachments.Item(i)
                temp_path = os.path.join(tmpdir, att.FileName)
                att.SaveAsFile(temp_path)
                with open(temp_path, "rb") as f:
                    file_content = f.read()
                files.append(("attachments", (att.FileName, file_content)))

            res = requests.post(settings.API_INGEST_URL, data=data, files=files, timeout=60)
            if res.status_code == 200:
                return True
            else:
                return False
    except Exception:
        return False
