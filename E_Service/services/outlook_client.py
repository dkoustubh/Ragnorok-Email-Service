"""Multi-backend Email Client — supports Outlook Desktop COM (Windows) and standard IMAP (Cross-platform)."""
import os
import tempfile
import requests
import email
import time
from email.header import decode_header
from loguru import logger
from config.settings import OUTLOOK_FOLDER, API_INGEST_URL, MONITORED_EMAIL, MAIL_CLIENT_MODE, IMAP_HOST, IMAP_PORT, IMAP_PASSWORD


def get_safe_property(item, name, default=""):
    """Safely get a property from an Outlook item, returning default on COM error."""
    try:
        val = getattr(item, name)
        if val is None:
            return default
        return val
    except Exception as e:
        logger.debug(f"Failed to read property '{name}' from item: {e}")
        return default


def get_sender_address_safe(mail_item) -> str:
    """Safely extract SMTP sender email address, resolving Exchange DN paths if necessary."""
    try:
        sender = mail_item.Sender
        if sender:
            # Check if type EX (Exchange organization user)
            if getattr(mail_item, "SenderEmailType", "") == "EX" or getattr(sender, "AddressEntryUserType", 0) == 30:
                try:
                    ex_user = sender.GetExchangeUser()
                    if ex_user and ex_user.PrimarySmtpAddress:
                        return ex_user.PrimarySmtpAddress
                except Exception as ex_err:
                    logger.debug(f"Failed resolving Exchange primary SMTP address: {ex_err}")
    except Exception as e:
        logger.debug(f"Failed to read Sender/Exchange fields: {e}")

    # Fallback to standard SenderEmailAddress
    return get_safe_property(mail_item, "SenderEmailAddress", "")


def get_attachments_safe(mail_item) -> list:
    """Safely list attachments of an Outlook item."""
    attachments = []
    try:
        count = mail_item.Attachments.Count
        for i in range(1, count + 1):
            try:
                att = mail_item.Attachments.Item(i)
                attachments.append({
                    "name": att.FileName,
                    "size": att.Size,
                    "item": att
                })
            except Exception as e:
                logger.debug(f"Failed to read attachment item {i}: {e}")
    except Exception as e:
        logger.debug(f"Failed to access Attachments collection: {e}")
    return attachments


class EmailClientWrapper:
    def __init__(self, mode: str):
        self.mode = mode
        self.imap_client = None
        self.outlook_namespace = None


class IMAPMessagesList:
    def __init__(self, ids, imap_client):
        self.ids = ids
        self.imap_client = imap_client
        self.Count = len(ids)

    def Item(self, index):
        # 1-based indexing to match Outlook MAPI Collections
        return (self.ids[index - 1], self.imap_client)


_client_instance = None


def get_outlook():
    """Initialize the configured email backend wrapper (Outlook COM or IMAP)."""
    global _client_instance
    if _client_instance is not None:
        return _client_instance

    mode = MAIL_CLIENT_MODE.lower()

    # On Windows: Always use Outlook Desktop COM (never silently fall back to IMAP)
    if os.name == "nt" and mode != "imap":
        # Automatically launch Outlook GUI if it's closed
        try:
            import subprocess
            output = subprocess.check_output('tasklist /FI "IMAGENAME eq outlook.exe"', shell=True).decode(errors='ignore')
            if "outlook.exe" not in output.lower():
                logger.info("Outlook GUI process not detected. Launching Outlook Desktop App...")
                subprocess.Popen('start outlook', shell=True)
                time.sleep(5)
        except Exception as e:
            logger.warning(f"Error checking/launching Outlook GUI: {e}")

        try:
            import pythoncom
            import win32com.client
            pythoncom.CoInitialize()
            outlook = win32com.client.Dispatch("Outlook.Application")
            namespace = outlook.GetNamespace("MAPI")
            # Verify Outlook works by fetching default Inbox folder
            _ = namespace.GetDefaultFolder(6)

            wrapper = EmailClientWrapper("outlook")
            wrapper.outlook_namespace = namespace
            _client_instance = wrapper
            logger.info("Successfully connected to Outlook Desktop COM namespace.")
            return wrapper
        except ImportError:
            raise Exception(
                "pywin32 package is not installed. Run: pip install pywin32\n"
                "Then restart the Sales Agent."
            )
        except Exception as e:
            raise Exception(
                f"Could not connect to Outlook Desktop: {e}\n\n"
                "Please make sure:\n"
                "  1. Microsoft Outlook is OPEN and logged in on this PC\n"
                "  2. Your email account is configured in Outlook\n"
                "  3. If Outlook shows a security prompt, click 'Allow'\n"
                "  4. Try restarting Outlook, then run this agent again"
            )

    # Non-Windows or explicit IMAP mode
    if mode == "imap" or os.name != "nt":
        import imaplib
        wrapper = EmailClientWrapper("imap")

        # Auto-resolve common IMAP hosts based on domain
        host = IMAP_HOST
        if not host and MONITORED_EMAIL:
            domain = MONITORED_EMAIL.split("@")[-1].lower()
            if "gmail.com" in domain:
                host = "imap.gmail.com"
            elif any(d in domain for d in ("outlook.com", "hotmail.com", "office365", "live.com")):
                host = "outlook.office365.com"

        if not host:
            raise Exception("IMAP_HOST is not set and could not be auto-resolved from MONITORED_EMAIL.")
        if not IMAP_PASSWORD:
            raise Exception("IMAP_PASSWORD is not set in .env. An App Password is required for Gmail/Outlook IMAP.")

        logger.info(f"Connecting to IMAP server {host}:{IMAP_PORT} for {MONITORED_EMAIL}...")
        try:
            mail = imaplib.IMAP4_SSL(host, IMAP_PORT)
            mail.login(MONITORED_EMAIL, IMAP_PASSWORD)
            mail.select("INBOX")
            wrapper.imap_client = mail
            _client_instance = wrapper
            logger.info("Successfully authenticated with IMAP server.")
            return wrapper
        except Exception as e:
            logger.error(f"IMAP connection failed: {e}")
            raise e

    raise Exception("No email backend available. Set MAIL_CLIENT_MODE to 'outlook' or 'imap' in .env.")


def get_inbox_emails(namespace):
    """Retrieve the latest emails from the configured Inbox folder."""
    if namespace.mode == "outlook":
        inbox = None
        
        # 1. Try to find the folder directly matching monitored email name
        if MONITORED_EMAIL:
            for folder in namespace.outlook_namespace.Folders:
                if MONITORED_EMAIL.lower() in folder.Name.lower():
                    try:
                        inbox = folder.Folders(OUTLOOK_FOLDER)
                        break
                    except Exception:
                        pass
                        
        # 2. Try to find the Inbox folder via Accounts SmtpAddress
        if inbox is None and MONITORED_EMAIL:
            try:
                for account in namespace.outlook_namespace.Accounts:
                    if account.SmtpAddress and MONITORED_EMAIL.lower() in account.SmtpAddress.lower():
                        delivery_store = account.DeliveryStore
                        inbox = delivery_store.GetDefaultFolder(6)
                        break
            except Exception as e:
                logger.debug(f"Failed to find inbox via Accounts list: {e}")
                
        # 3. Try to find via Store DisplayName
        if inbox is None and MONITORED_EMAIL:
            try:
                for store in namespace.outlook_namespace.Stores:
                    if store.DisplayName and MONITORED_EMAIL.lower() in store.DisplayName.lower():
                        inbox = store.GetDefaultFolder(6)
                        break
            except Exception as e:
                logger.debug(f"Failed to find inbox via Stores list: {e}")

        # 4. If still not found and MONITORED_EMAIL was specified, raise strict exception
        if inbox is None:
            if MONITORED_EMAIL:
                raise Exception(
                    f"Strict Ingestion Error: Mailbox for '{MONITORED_EMAIL}' was not found in Outlook.\n"
                    f"Please verify that this account is added in your Outlook Desktop App."
                )
            else:
                inbox = namespace.outlook_namespace.GetDefaultFolder(6)  # olFolderInbox = 6
                
        messages = inbox.Items
        messages.Sort("[ReceivedTime]", True)
        return messages
    else:
        # IMAP: fetch message IDs (newest first)
        status, messages = namespace.imap_client.search(None, "ALL")
        if status != "OK":
            return IMAPMessagesList([], namespace.imap_client)
        mail_ids = messages[0].split()
        mail_ids.reverse()
        return IMAPMessagesList(mail_ids[:50], namespace.imap_client)


def _read_imap_email(msg_id, imap_client) -> dict:
    """Fetch and parse raw email via IMAP."""
    status, data = imap_client.fetch(msg_id, "(RFC822)")
    if status != "OK" or not data or not data[0]:
        raise Exception(f"Failed to fetch IMAP message ID: {msg_id}")

    raw_email = data[0][1]
    msg = email.message_from_bytes(raw_email)

    # Decode Subject
    subject = ""
    subject_header = msg.get("Subject", "")
    if subject_header:
        for part, encoding in decode_header(subject_header):
            if isinstance(part, bytes):
                subject += part.decode(encoding or "utf-8", errors="ignore")
            else:
                subject += part

    # Sender info
    sender = msg.get("From", "")

    # Extract Body and Attachments
    body = ""
    html_body = ""
    attachments = []

    if msg.is_multipart():
        for part in msg.walk():
            content_type = part.get_content_type()
            content_disposition = str(part.get("Content-Disposition"))

            if "attachment" in content_disposition:
                filename = part.get_filename()
                if filename:
                    decoded_filename = ""
                    for p, encoding in decode_header(filename):
                        if isinstance(p, bytes):
                            decoded_filename += p.decode(encoding or "utf-8", errors="ignore")
                        else:
                            decoded_filename += p
                    payload = part.get_payload(decode=True)
                    size = len(payload) if payload else 0
                    attachments.append({
                        "name": decoded_filename,
                        "size": size,
                        "part": part
                    })
            else:
                if content_type == "text/plain":
                    payload = part.get_payload(decode=True)
                    if payload:
                        body += payload.decode("utf-8", errors="ignore")
                elif content_type == "text/html":
                    payload = part.get_payload(decode=True)
                    if payload:
                        html_body += payload.decode("utf-8", errors="ignore")
    else:
        content_type = msg.get_content_type()
        payload = msg.get_payload(decode=True)
        if payload:
            if content_type == "text/plain" or content_type == "text/html":
                body = payload.decode("utf-8", errors="ignore")

    entry_id = msg_id.decode("utf-8") if isinstance(msg_id, bytes) else str(msg_id)

    return {
        "entry_id": entry_id,
        "subject": subject,
        "sender": sender,
        "sender_name": sender,
        "body": body or html_body,
        "html_body": html_body,
        "received_time": msg.get("Date", ""),
        "attachment_count": len(attachments),
        "attachments": [{"name": a["name"], "size": a["size"]} for a in attachments],
        "_attachments_parts": attachments,
        "_msg": msg
    }


def read_email(mail_item) -> dict:
    """Extract metadata, body, and attachment structures from Outlook/IMAP mail handle."""
    if isinstance(mail_item, tuple):
        msg_id, imap_client = mail_item
        return _read_imap_email(msg_id, imap_client)
    else:
        # Outlook COM
        entry_id = get_safe_property(mail_item, "EntryID", "")
        if not entry_id:
            subj = get_safe_property(mail_item, "Subject", "NoSubject")
            rtime = str(get_safe_property(mail_item, "ReceivedTime", "NoTime"))
            entry_id = f"fallback-{hash(subj + rtime)}"

        subject = get_safe_property(mail_item, "Subject", "")
        sender_email = get_sender_address_safe(mail_item)
        sender_name = get_safe_property(mail_item, "SenderName", "")
        
        if sender_name and sender_email:
            sender = f"{sender_name} <{sender_email}>"
        elif sender_email:
            sender = sender_email
        else:
            sender = sender_name or "Unknown Sender"

        body = get_safe_property(mail_item, "Body", "")
        html_body = get_safe_property(mail_item, "HTMLBody", "")
        
        # Set received_time, defaulting to current time if missing or empty
        received_time = str(get_safe_property(mail_item, "ReceivedTime", ""))
        if not received_time or received_time.strip() == "":
            received_time = time.strftime("%Y-%m-%d %H:%M:%S")

        atts_safe = get_attachments_safe(mail_item)
        attachments = [{"name": a["name"], "size": a["size"]} for a in atts_safe]

        return {
            "entry_id": entry_id,
            "subject": subject,
            "sender": sender,
            "sender_name": sender_name,
            "body": body,
            "html_body": html_body,
            "received_time": received_time,
            "attachment_count": len(attachments),
            "attachments": attachments,
        }



def _parse_sender_parts(sender_str: str):
    """Extract email address and display name from a sender string like 'John Doe <john@example.com>'."""
    import re
    match = re.search(r'<(.+?)>', sender_str)
    email_addr = match.group(1) if match else sender_str
    name_part = sender_str.split('<')[0].strip().strip('"') if '<' in sender_str else email_addr.split('@')[0]
    domain = email_addr.split('@')[1] if '@' in email_addr else "Unknown"
    return email_addr, name_part, domain


def upload_to_api(mail_item) -> bool:
    """Submit the email and attachments to the Ragnarok Database API (POST /api/v1/emails)."""
    import base64
    try:
        if isinstance(mail_item, tuple):
            msg_id, imap_client = mail_item
            data_dict = _read_imap_email(msg_id, imap_client)

            sender_str = str(data_dict["sender"])
            sender_email, sender_name, sender_domain = _parse_sender_parts(sender_str)

            documents = []
            for att in data_dict.get("_attachments_parts", []):
                part = att["part"]
                payload = part.get_payload(decode=True)
                if payload is not None:
                    documents.append({
                        "document_base64": base64.b64encode(payload).decode("utf-8"),
                        "document_type": os.path.splitext(att["name"])[1].lstrip(".") or "bin",
                        "document_name": att["name"],
                        "is_valid": True
                    })

            json_payload = {
                "client_name": sender_domain or sender_name,
                "client_emails": [sender_email],
                "user_name": MONITORED_EMAIL.split("@")[0] if MONITORED_EMAIL else "Sales User",
                "user_email": MONITORED_EMAIL or "",
                "email_body_text": str(data_dict["body"] or ""),
                "signature": "",
                "documents": documents
            }

            res = requests.post(API_INGEST_URL, json=json_payload, timeout=120)
            if res.status_code == 200:
                logger.info(f"Uploaded via IMAP + Ragnarok API: {data_dict['subject']}")
                return True
            else:
                logger.error(f"Ragnarok API returned {res.status_code}: {res.text}")
                return False
        else:
            # Outlook COM path
            data_dict = read_email(mail_item)

            sender_str = str(data_dict["sender"])
            sender_email, sender_name, sender_domain = _parse_sender_parts(sender_str)

            documents = []
            with tempfile.TemporaryDirectory() as tmpdir:
                atts_safe = get_attachments_safe(mail_item)
                for att_info in atts_safe:
                    try:
                        att = att_info["item"]
                        temp_path = os.path.join(tmpdir, att_info["name"])
                        att.SaveAsFile(temp_path)
                        with open(temp_path, "rb") as f:
                            file_content = f.read()
                        documents.append({
                            "document_base64": base64.b64encode(file_content).decode("utf-8"),
                            "document_type": os.path.splitext(att_info["name"])[1].lstrip(".") or "bin",
                            "document_name": att_info["name"],
                            "is_valid": True
                        })
                    except Exception as att_err:
                        logger.error(f"Failed to extract attachment {att_info['name']}: {att_err}")

                json_payload = {
                    "client_name": sender_domain or sender_name,
                    "client_emails": [sender_email],
                    "user_name": MONITORED_EMAIL.split("@")[0] if MONITORED_EMAIL else "Sales User",
                    "user_email": MONITORED_EMAIL or "",
                    "email_body_text": str(data_dict["body"] or ""),
                    "signature": "",
                    "documents": documents
                }

                res = requests.post(API_INGEST_URL, json=json_payload, timeout=120)
                if res.status_code == 200:
                    logger.info(f"Uploaded via Outlook + Ragnarok API: {data_dict['subject']}")
                    return True
                else:
                    logger.error(f"Ragnarok API returned {res.status_code}: {res.text}")
                    return False
    except Exception as e:
        logger.error(f"Ragnarok API upload failed: {e}")
        return False


