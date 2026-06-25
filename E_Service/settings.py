import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

API_INGEST_URL = os.getenv("API_INGEST_URL", "http://192.168.11.86/api/v1/emails")
MONITORED_EMAIL = os.getenv("MONITORED_EMAIL", "")
CHECK_INTERVAL_SECONDS = int(os.getenv("CHECK_INTERVAL_SECONDS", "15"))
OUTLOOK_FOLDER = os.getenv("OUTLOOK_FOLDER", "Inbox")

DB_PATH = BASE_DIR / "processed.db"
