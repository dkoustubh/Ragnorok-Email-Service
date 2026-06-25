import sys
import time
import email.utils
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from loguru import logger

import config.settings as settings
from database.repository import init_db, is_processed, mark_processed
from services.outlook_client import get_outlook, get_inbox_emails, read_email, upload_to_api
from services.rfq_detector import is_rfq_email
from services.tui import prompt_email, Dashboard, show_progress_bar, CLEAR_SCREEN, BOLD, RESET, RED, YELLOW

# Configure background file logging (does not print to stderr to avoid breaking TUI)
logger.remove()
logger.add(
    settings.LOG_DIR / "agent_{time}.log",
    rotation="10 MB",
    retention="30 days",
    level="DEBUG",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}"
)


def parse_received_time_to_datetime(s: str) -> datetime:
    if not s or s == "N/A":
        return datetime.min
    try:
        dt = email.utils.parsedate_to_datetime(s)
        return dt.replace(tzinfo=None)
    except Exception:
        pass

    try:
        clean_str = s.strip()[:19]
        return datetime.strptime(clean_str, "%Y-%m-%d %H:%M:%S")
    except Exception:
        pass

    try:
        clean_str = s.strip()[:10]
        return datetime.strptime(clean_str, "%Y-%m-%d")
    except Exception:
        pass

    return datetime.min


def process_mailbox(dashboard: Dashboard):
    """Scan inbox, detect RFQs, forward and track."""
    dashboard.last_scanned = time.strftime("%Y-%m-%d %H:%M:%S")
    
    from database.repository import get_config, set_config
    init_completed = get_config("initial_import_completed") == "true"
    import_mode = get_config("import_mode") or "count"
    import_value = get_config("import_value") or "50"
    
    try:
        namespace = get_outlook()
        messages = get_inbox_emails(namespace)
    except Exception as e:
        dashboard.update_checkpoint("outlook", "failed")
        dashboard.add_log("R", f"Outlook connection failed: {e}")
        logger.error(f"Outlook COM connection error: {e}")
        return 0

    dashboard.update_checkpoint("outlook", "ok")
    processed_count = 0
    total_messages = messages.Count
    
    # Configure limits
    if not init_completed:
        if import_mode == "count":
            limit = int(import_value)
        else:
            limit = total_messages
    else:
        limit = 50

    start_date_obj = None
    if not init_completed and import_mode == "date":
        try:
            start_date_obj = datetime.strptime(import_value, "%d%m%y")
        except Exception as date_err:
            logger.error(f"Failed to parse initial start date {import_value}: {date_err}")

    dashboard.add_log("I", f"Scanning inbox (Limit: {limit} emails)...")

    for i in range(min(total_messages, limit)):
        try:
            mail = messages.Item(i + 1)
            data = read_email(mail)
            dashboard.emails_checked += 1

            # Stop scanning if date filter is active and email is older
            if not init_completed and import_mode == "date" and start_date_obj:
                mail_date = parse_received_time_to_datetime(data.get("received_time"))
                if mail_date < start_date_obj:
                    dashboard.add_log("I", f"Reached email older than start date ({start_date_obj.strftime('%Y-%m-%d')}). Stopping scan.")
                    break

            if is_processed(data["entry_id"]):
                continue

            dashboard.rfqs_detected += 1
            dashboard.add_log("Y", f"Found Email: '{data['subject'][:30]}...' from {data['sender']}")
            logger.info(f"Ingesting Email: {data['subject']} from {data['sender']}")
            
            dashboard.add_log("B", f"Uploading to server at {settings.API_INGEST_URL}...")
            delivered = upload_to_api(mail)
            
            # Normalize received time string for database and TUI
            mail_date = parse_received_time_to_datetime(data.get("received_time"))
            normalized_received_at = mail_date.strftime("%Y-%m-%d %H:%M:%S") if mail_date != datetime.min else None
            
            if delivered:
                dashboard.uploads_success += 1
                dashboard.last_synced = time.strftime("%Y-%m-%d %H:%M:%S")
                # Update last email details on dashboard
                dashboard.last_email_sender = data.get("sender", "Unknown")
                dashboard.last_email_subject = data.get("subject", "No Subject")
                dashboard.last_email_time = normalized_received_at or data.get("received_time", "N/A")
                atts = data.get("attachments", [])
                dashboard.last_email_attachment_count = len(atts)
                
                # Extract unique, uppercase file types (extensions)
                unique_types = sorted(list(set([Path(a["name"]).suffix.lstrip('.').upper() for a in atts if Path(a["name"]).suffix])))
                att_types_str = ", ".join(unique_types) if unique_types else "None"
                dashboard.last_email_attachment_types = att_types_str
                
                if atts:
                    dashboard.last_email_attachments = ", ".join([a["name"] for a in atts])
                else:
                    dashboard.last_email_attachments = "None"
                dashboard.add_log("G", "Delivery successful! Logged in local Database.")
            else:
                dashboard.add_log("R", "Delivery failed. Will retry next cycle.")
            
            atts = data.get("attachments", [])
            att_names = ", ".join([a["name"] for a in atts]) if atts else "None"
            unique_types = sorted(list(set([Path(a["name"]).suffix.lstrip('.').upper() for a in atts if Path(a["name"]).suffix])))
            att_types = ", ".join(unique_types) if unique_types else "None"
            
            mark_processed(
                entry_id=data["entry_id"],
                subject=data["subject"],
                sender=data["sender"],
                forwarded=delivered,
                received_at=normalized_received_at,
                attachment_count=len(atts),
                attachment_names=att_names,
                attachment_types=att_types
            )
            processed_count += 1

        except Exception as e:
            logger.error(f"Error processing email item index {i}: {e}")

    if not init_completed:
        set_config("initial_import_completed", "true")
        dashboard.add_log("G", "Initial history import completed successfully!")
    elif processed_count > 0:
        dashboard.add_log("G", f"Interception cycle complete. {processed_count} new RFQs forwarded.")
    else:
        dashboard.add_log("I", "Interception cycle complete. No new RFQs found.")
        
    return processed_count


def main():
    # 1. Verify Monitored Email exists, if not, prompt user
    print(CLEAR_SCREEN, end="")
    monitored_email = settings.MONITORED_EMAIL
    
    if not monitored_email:
        monitored_email = prompt_email()
        # Reload env settings
        load_dotenv(Path(__file__).resolve().parent / ".env", override=True)
        import importlib
        importlib.reload(settings)
        settings.MONITORED_EMAIL = monitored_email

    # 2. Start TUI Dashboard
    dashboard = Dashboard(monitored_email)
    
    # Configure in-memory logging for the TUI live log view
    logger.add(
        lambda msg: dashboard.add_system_log(msg),
        level="DEBUG",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level: <5} | {message}"
    )

    dashboard.draw()
    time.sleep(0.5)

    # 3. Process Checkpoint loaders
    # Checkpoint: Env Load
    show_progress_bar("Loading System Configurations...", 0.6)
    dashboard.update_checkpoint("env", "ok")
    dashboard.add_log("G", "Environment configurations parsed successfully.")

    # Checkpoint: DB Setup
    show_progress_bar("Initializing local database repository...", 0.8)
    try:
        init_db()
        dashboard.update_checkpoint("db", "ok")
        dashboard.add_log("G", "SQLite database verified (WAL mode enabled).")
        
        # Check if initial import scope is configured, if not, prompt
        from database.repository import get_config, set_config
        if not get_config("initial_import_completed"):
            print(CLEAR_SCREEN, end="")
            from services.tui import prompt_initial_import_scope
            scope = prompt_initial_import_scope()
            set_config("import_mode", scope["mode"])
            set_config("import_value", scope["value"])
            # Clear screen and redraw dashboard
            print(CLEAR_SCREEN, end="")
            dashboard.draw()
        
        # Load last ingested email details from DB
        from database.repository import get_last_processed_email
        last_email = get_last_processed_email()
        if last_email:
            dashboard.last_email_sender = last_email.get("sender", "N/A")
            dashboard.last_email_subject = last_email.get("subject", "N/A")
            dashboard.last_email_time = last_email.get("received_at") or last_email.get("processed_at") or "N/A"
            dashboard.last_email_attachments = last_email.get("attachment_names", "None")
            dashboard.last_email_attachment_count = last_email.get("attachment_count", 0)
            dashboard.last_email_attachment_types = last_email.get("attachment_types", "None")
    except Exception as e:
        dashboard.update_checkpoint("db", "failed")
        dashboard.add_log("R", f"Database initialization failed: {e}")
        logger.error(f"DB Init Error: {e}")
        sys.exit(1)

    # Checkpoint: Outlook COM Link
    show_progress_bar("Linking with Microsoft Outlook...", 1.0)
    try:
        get_outlook()
        dashboard.update_checkpoint("outlook", "ok")
        dashboard.add_log("G", "Outlook Desktop App link established.")
        

    except Exception as e:
        dashboard.update_checkpoint("outlook", "failed")
        dashboard.add_log("R", f"Failed to link with Outlook: {e}")
        logger.error(f"Outlook Link Error: {e}")
        # We don't exit here; the poller will retry in the loop.

    dashboard.update_checkpoint("poller", "ok")
    dashboard.add_log("G", "Ragnarok daemon started. Press Ctrl+C to stop.")

    # 4. Polling loop
    while True:
        try:
            if not dashboard.is_paused and not dashboard.is_stopped:
                process_mailbox(dashboard)
            elif dashboard.is_paused:
                dashboard.update_checkpoint("poller", "paused")
            elif dashboard.is_stopped:
                dashboard.update_checkpoint("poller", "stopped")
        except KeyboardInterrupt:
            print(f"\n{YELLOW}[Ragnarok] Exiting Sales Agent gracefully...{RESET}\n")
            sys.exit(0)
        except Exception as e:
            dashboard.add_log("R", f"Loop error: {e}")
            logger.error(f"Loop error: {e}")

        # Sleep interval countdown log on dashboard (interruptible by trigger_scan)
        for sec in range(settings.CHECK_INTERVAL, -1, -1):
            dashboard.seconds_remaining = sec
            if dashboard.trigger_scan:
                break
            dashboard.draw()
            time.sleep(1)
        dashboard.trigger_scan = False


if __name__ == "__main__":
    main()
