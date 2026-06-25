"""SQLite database for tracking processed emails to prevent duplicates."""
import sqlite3
from config.settings import DB_PATH


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH))
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS processed_emails (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_id TEXT UNIQUE NOT NULL,
                subject TEXT,
                sender TEXT,
                processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                forwarded INTEGER DEFAULT 0,
                received_at TEXT,
                attachment_count INTEGER DEFAULT 0,
                attachment_names TEXT,
                attachment_types TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS system_config (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)
        # Dynamically add columns if table already exists without them (migration)
        cursor = conn.execute("PRAGMA table_info(processed_emails)")
        existing_cols = [row[1] for row in cursor.fetchall()]
        
        if "received_at" not in existing_cols:
            conn.execute("ALTER TABLE processed_emails ADD COLUMN received_at TEXT")
        if "attachment_count" not in existing_cols:
            conn.execute("ALTER TABLE processed_emails ADD COLUMN attachment_count INTEGER DEFAULT 0")
        if "attachment_names" not in existing_cols:
            conn.execute("ALTER TABLE processed_emails ADD COLUMN attachment_names TEXT")
        if "attachment_types" not in existing_cols:
            conn.execute("ALTER TABLE processed_emails ADD COLUMN attachment_types TEXT")


def get_config(key: str) -> str:
    try:
        with get_connection() as conn:
            row = conn.execute("SELECT value FROM system_config WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None
    except Exception:
        return None


def set_config(key: str, value: str):
    try:
        with get_connection() as conn:
            conn.execute("INSERT OR REPLACE INTO system_config (key, value) VALUES (?, ?)", (key, value))
    except Exception:
        pass


def is_processed(entry_id: str) -> bool:
    with get_connection() as conn:
        row = conn.execute("SELECT 1 FROM processed_emails WHERE entry_id = ? AND forwarded = 1", (entry_id,)).fetchone()
    return row is not None


def mark_processed(
    entry_id: str,
    subject: str,
    sender: str,
    forwarded: bool = True,
    received_at: str = None,
    attachment_count: int = 0,
    attachment_names: str = None,
    attachment_types: str = None
):
    with get_connection() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO processed_emails 
               (entry_id, subject, sender, forwarded, received_at, attachment_count, attachment_names, attachment_types) 
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (entry_id, subject, sender, int(forwarded), received_at, attachment_count, attachment_names, attachment_types),
        )


def get_stats() -> dict:
    """Query SQLite database for counts of processed emails (Today, Yesterday, Last 7 Days)."""
    stats = {"today": 0, "yesterday": 0, "week": 0}
    try:
        with get_connection() as conn:
            # Today
            stats["today"] = conn.execute(
                """SELECT COUNT(*) FROM processed_emails 
                   WHERE coalesce(date(received_at), date(processed_at, 'localtime')) = date('now', 'localtime') 
                   AND forwarded = 1"""
            ).fetchone()[0]
            # Yesterday
            stats["yesterday"] = conn.execute(
                """SELECT COUNT(*) FROM processed_emails 
                   WHERE coalesce(date(received_at), date(processed_at, 'localtime')) = date('now', '-1 day', 'localtime') 
                   AND forwarded = 1"""
            ).fetchone()[0]
            # Week
            stats["week"] = conn.execute(
                """SELECT COUNT(*) FROM processed_emails 
                   WHERE coalesce(date(received_at), date(processed_at, 'localtime')) >= date('now', '-7 days', 'localtime') 
                   AND forwarded = 1"""
            ).fetchone()[0]
    except Exception as e:
        pass
    return stats


def get_last_processed_email() -> dict:
    """Query SQLite database for the details of the last successfully forwarded email."""
    try:
        with get_connection() as conn:
            row = conn.execute(
                """SELECT sender, subject, processed_at, received_at, attachment_count, attachment_names, attachment_types 
                   FROM processed_emails WHERE forwarded = 1 ORDER BY id DESC LIMIT 1"""
            ).fetchone()
            if row:
                return {
                    "sender": row[0],
                    "subject": row[1],
                    "processed_at": row[2],
                    "received_at": row[3],
                    "attachment_count": row[4],
                    "attachment_names": row[5],
                    "attachment_types": row[6]
                }
    except Exception:
        pass
    return None


