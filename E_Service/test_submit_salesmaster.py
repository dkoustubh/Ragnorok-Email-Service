import requests
import time
import psycopg2
import json

url = "http://192.168.11.86/api/v1/emails/submit"

# Using the requested example client and sales receiver
data = {
    "message_id": "test_salesmaster_msg_999",
    "sender": "Anant Mehta <anant.mehta@global.com>",
    "subject": "RFQ - Central Conveyer Design Project",
    "date": "2026-06-17 11:10:00",
    "body": "Hello Atharva,\n\nPlease find the attached RFQ specification and drawings for the conveyer project.\n\nBest regards,\nAnant Mehta\nGlobal Corp.",
    "recipient": "atharva.talghatti@ats-group.com"
}

files = [
    ("attachments", ("rfq_spec.pdf", b"%PDF-1.5 Mock PDF content for RFQ", "application/pdf")),
    ("attachments", ("layout_drawing.dwg", b"Mock DWG CAD drawing binary content data", "application/octet-stream"))
]

print(f"Submitting test email to salesmaster via ingestion API: {url}...")
try:
    res = requests.post(url, data=data, files=files, timeout=30)
    print(f"Ingestion API Response Status Code: {res.status_code}")
    print(res.json())
except Exception as e:
    print(f"Error calling Ingestion API: {e}")

print("\nWaiting 6 seconds for RabbitMQ worker to process task and persist to DB...")
time.sleep(6)

DB_HOST = "192.168.11.86"
DB_PORT = "5432"
DB_USER = "admin"
DB_PASS = "Ats@123*"
DB_NAME = "email_service"

try:
    print(f"\nConnecting to PostgreSQL at {DB_HOST}:{DB_PORT}/{DB_NAME} to verify tables...")
    conn = psycopg2.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASS, dbname=DB_NAME)
    cur = conn.cursor()
    
    # 1. Check parent salesmaster table
    print("\nChecking 'salesmaster' table...")
    cur.execute("""
        SELECT id, message_id, client_name, client_companyname, client_email, salesperson_email,
               subject, mail_body_txt, mail_body_json, received_day_date, received_time,
               attachments, nas_backup_path, processed_at
        FROM salesmaster
        WHERE message_id = %s
    """, (data["message_id"],))
    
    row = cur.fetchone()
    if row:
        print("[SUCCESS] Found record in 'salesmaster' table!")
        cols = [
            "id", "message_id", "client_name", "client_companyname", "client_email", "salesperson_email",
            "subject", "mail_body_txt", "mail_body_json", "received_day_date", "received_time",
            "attachments", "nas_backup_path", "processed_at"
        ]
        record = dict(zip(cols, row))
        for key, val in record.items():
            print(f"  {key}: {val}")
            
        email_id = record["id"]
        
        # 2. Check child salesmaster_attachments table (foreign key relation verification)
        print("\nChecking 'salesmaster_attachments' child table (relational foreign key)...")
        cur.execute("""
            SELECT id, sales_email_id, filename, content_type, size, LENGTH(content) as content_length
            FROM salesmaster_attachments
            WHERE sales_email_id = %s
        """, (email_id,))
        att_rows = cur.fetchall()
        print(f"Found {len(att_rows)} attachments in relational database:")
        for r in att_rows:
            print(f"  - Attachment ID: {r[0]} | Linked Email ID: {r[1]} | Filename: {r[2]} | Type: {r[3]} | Declared Size: {r[4]} bytes | Stored Size: {r[5]} bytes")
            
        # 3. Clean up the test records so we don't leave garbage in the production DB
        print("\nCleaning up test records from database...")
        cur.execute("DELETE FROM salesmaster WHERE id = %s", (email_id,))
        conn.commit()
        print("[SUCCESS] Database cleaned up successfully.")
    else:
        print("[FAIL] Record not found in 'salesmaster' table.")
        
    cur.close()
    conn.close()
except Exception as e:
    print(f"Database verification error: {e}")
