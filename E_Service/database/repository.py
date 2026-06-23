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
                forwarded INTEGER DEFAULT 0
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS system_config (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)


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


def mark_processed(entry_id: str, subject: str, sender: str, forwarded: bool = True):
    with get_connection() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO processed_emails (entry_id, subject, sender, forwarded) VALUES (?, ?, ?, ?)",
            (entry_id, subject, sender, int(forwarded)),
        )


def get_stats() -> dict:
    """Query SQLite database for counts of processed emails (Today, Yesterday, Last 7 Days)."""
    stats = {"today": 0, "yesterday": 0, "week": 0}
    try:
        with get_connection() as conn:
            # Today
            stats["today"] = conn.execute(
                "SELECT COUNT(*) FROM processed_emails WHERE date(processed_at, 'localtime') = date('now', 'localtime')"
            ).fetchone()[0]
            # Yesterday
            stats["yesterday"] = conn.execute(
                "SELECT COUNT(*) FROM processed_emails WHERE date(processed_at, 'localtime') = date('now', '-1 day', 'localtime')"
            ).fetchone()[0]
            # Week
            stats["week"] = conn.execute(
                "SELECT COUNT(*) FROM processed_emails WHERE date(processed_at, 'localtime') >= date('now', '-7 days', 'localtime')"
            ).fetchone()[0]
    except Exception as e:
        pass
    return stats

