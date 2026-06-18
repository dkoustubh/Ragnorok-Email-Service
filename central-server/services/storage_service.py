"""Storage service supporting local folder storage and remote SMB NAS uploads."""
import io
import json
import re
import socket
from datetime import datetime
from pathlib import Path
from loguru import logger
from smb.SMBConnection import SMBConnection
from app.config import STORAGE_ROOT, STORAGE_MODE, NAS_URL, NAS_USER, NAS_PASSWORD, NAS_FOLDER


def _sanitize(name: str) -> str:
    """Sanitize string for use as directory/file name."""
    name = re.sub(r'[<>:"/\\|?*]', '_', name.strip())
    return name[:100] or "Unknown"


def parse_user_folder(email: str) -> str:
    """Parse monitored email to a formatted username folder name (e.g. Koustubh Deodhar)."""
    if not email:
        return "General"
    username = email.split("@")[0]
    parts = re.split(r"[._]", username)
    return " ".join(p.capitalize() for p in parts if p)


def _ensure_smb_dirs(conn, share_name: str, path_parts: list[str]):
    """Recursively create directories on the SMB share if they do not exist."""
    current_path = ""
    for part in path_parts:
        if not part:
            continue
        current_path = f"{current_path}/{part}" if current_path else part
        try:
            conn.createDirectory(share_name, current_path)
            logger.debug(f"Created SMB directory: {current_path}")
        except Exception:
            # Directory already exists or creation failed (which is fine, we continue)
            pass


def store_email(email_data: dict, attachment_bytes: dict[str, bytes]) -> str:
    """Store email body and attachments either locally or to remote Windows SMB NAS."""
    recipient = email_data.get("recipient", "")
    user_folder = parse_user_folder(recipient)
    date_dir = datetime.now().strftime("%d%m%Y")  # DDMMYYYY format
    
    # Unique subfolder per email to prevent overwriting
    safe_subject = _sanitize(email_data.get("subject", "No Subject"))
    safe_msg_id = _sanitize(email_data.get("id", "No_ID"))
    email_folder = f"{safe_subject}_{safe_msg_id}"[:100]
    
    # Metadata for JSON backup
    body_json = {
        "subject": email_data.get("subject", ""),
        "from": email_data.get("from", ""),
        "recipient": recipient,
        "date": email_data.get("date", ""),
        "body": email_data.get("body", ""),
        "attachment_count": len(attachment_bytes),
    }

    if STORAGE_MODE == "nas":
        try:
            # Parse host from NAS_URL
            nas_host = NAS_URL.replace("http://", "").replace("https://", "").split(":")[0].split("/")[0]
            share_name = NAS_FOLDER
            
            logger.info(f"Connecting to SMB NAS at {nas_host} (Share: {share_name})...")
            conn = SMBConnection(
                NAS_USER,
                NAS_PASSWORD,
                my_name="central-server",
                remote_name="nas-server",
                use_ntlm_v2=True
            )
            
            # Connect on standard SMB port 445, fallback to 139
            connected = conn.connect(nas_host, 445, timeout=5)
            if not connected:
                connected = conn.connect(nas_host, 139, timeout=5)
                
            if not connected:
                raise Exception("Could not establish SMB connection to NAS host.")

            # Ensure remote paths exist on SMB: Sales/<User Name>/<DDMMYYYY>/<Email_Folder>
            path_parts = ["Sales", user_folder, date_dir, email_folder]
            _ensure_smb_dirs(conn, share_name, path_parts)
            
            # Save body.txt
            body_txt_path = f"Sales/{user_folder}/{date_dir}/{email_folder}/body.txt"
            body_bytes = email_data.get("body", "").encode("utf-8")
            conn.storeFile(share_name, body_txt_path, io.BytesIO(body_bytes))
            
            # Save body.json
            body_json_path = f"Sales/{user_folder}/{date_dir}/{email_folder}/body.json"
            json_bytes = json.dumps(body_json, indent=2, ensure_ascii=False).encode("utf-8")
            conn.storeFile(share_name, body_json_path, io.BytesIO(json_bytes))
            
            # Save attachments
            for filename, data in attachment_bytes.items():
                safe_name = _sanitize(filename)
                att_path = f"Sales/{user_folder}/{date_dir}/{email_folder}/{safe_name}"
                conn.storeFile(share_name, att_path, io.BytesIO(data))
                logger.debug(f"Saved attachment to SMB NAS: {safe_name}")
                
            conn.close()
            storage_path = f"smb://{nas_host}/{share_name}/Sales/{user_folder}/{date_dir}/{email_folder}"
            logger.info(f"Stored email to remote SMB NAS: {storage_path}")
            return storage_path
            
        except Exception as e:
            logger.error(f"Failed to save to SMB NAS: {e}. Falling back to local storage.")
            # Fall through to local fallback

    # Local fallback
    email_dir = STORAGE_ROOT / "Sales" / user_folder / date_dir / email_folder
    email_dir.mkdir(parents=True, exist_ok=True)

    (email_dir / "body.txt").write_text(email_data.get("body", ""), encoding="utf-8")
    (email_dir / "body.json").write_text(json.dumps(body_json, indent=2, ensure_ascii=False), encoding="utf-8")

    for filename, data in attachment_bytes.items():
        safe_name = _sanitize(filename)
        (email_dir / safe_name).write_bytes(data)

    logger.info(f"Stored email locally: {email_dir}")
    return str(email_dir)
