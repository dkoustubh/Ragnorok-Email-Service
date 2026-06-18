import sys
import os
from pathlib import Path

# Add parent dir to path
sys.path.append(str(Path(__file__).resolve().parent))

from mac_agent import get_recent_emails

print("Fetching recent emails from Outlook...")
emails = get_recent_emails()
print(f"Found {len(emails)} emails:")
for e in emails[:10]:
    print(f"- Subject: {e['subject']}")
    print(f"  Sender: {e['sender']}")
    print(f"  Date: {e['date']}")
