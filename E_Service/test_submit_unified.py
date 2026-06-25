import requests
import time
import psycopg2

url = "http://192.168.11.86/api/v1/emails/submit"

data = {
    "message_id": f"test_unified_message_{int(time.time())}",
    "sender": "Gaurav Yadav <gaurav@ats-group.com>",
    "subject": "RFQ - Test Unified Table Ingestion",
    "date": time.strftime("%Y-%m-%d %H:%M:%S"),
    "body": "This is a body for testing the new unified_emails table.",
    "recipient": "gaurav@ats-group.com"
}

files = [
    ("attachments", ("project_spec.pdf", b"%PDF-1.5 Spec sheet content", "application/pdf")),
    ("attachments", ("layout.png", b"\x89PNG\r\n\x1a\n Image layout content", "image/png"))
]

print(f"Submitting test email with attachments to {url}...")
res = requests.post(url, data=data, files=files)
print(f"Status Code: {res.status_code}")
print(res.json())

print("Waiting 5 seconds for RabbitMQ worker to process and save...")
time.sleep(5)

DB_HOST = "192.168.11.86"
DB_PORT = "5432"
DB_USER = "admin"
DB_PASS = "Ats@123*"
DB_NAME = "email_service"

try:
    print(f"\nConnecting to Postgres at {DB_HOST} to check unified_emails table...")
    conn = psycopg2.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASS, dbname=DB_NAME)
    cur = conn.cursor()
    
    cur.execute("SELECT id, message_id, subject, attachments FROM unified_emails WHERE message_id = %s", (data["message_id"],))
    r = cur.fetchone()
    if r:
        print(f"[SUCCESS] Found record in unified_emails!")
        print(f"  ID: {r[0]}")
        print(f"  MessageID: {r[1]}")
        print(f"  Subject: {r[2]}")
        print(f"  Attachments JSON: {r[3]}")
    else:
        print("[FAIL] Record not found in unified_emails table.")
        
    cur.close()
    conn.close()
except Exception as e:
    print(f"Database Query Error: {e}")
