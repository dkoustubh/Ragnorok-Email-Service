import requests
import time
import psycopg2

check_url = "http://192.168.11.86/api/v1/emails/check/test_dup_999"
submit_url = "http://192.168.11.86/api/v1/emails/submit"

print(f"Step 1: Checking if 'test_dup_999' exists on server (should be False)...")
try:
    res = requests.get(check_url, timeout=10)
    print(f"Response: {res.json()}")
    assert res.json()["exists"] is False, "Expected exists to be False initially"
except Exception as e:
    print(f"Error: {e}")

print("\nStep 2: Submitting 'test_dup_999' to ingestion API...")
data = {
    "message_id": "test_dup_999",
    "sender": "Gaear Yadav <gaear@ats-group.com>",
    "subject": "Test Duplicate Ingestion Prevention",
    "date": "2026-06-17 12:05:00",
    "body": "This email tests the duplicate checking endpoint.",
    "recipient": "gaear@ats-group.com"
}
try:
    res = requests.post(submit_url, data=data, timeout=10)
    print(f"Ingestion Response: {res.json()}")
except Exception as e:
    print(f"Error: {e}")

print("\nWaiting 6 seconds for processing...")
time.sleep(6)

print(f"\nStep 3: Re-checking if 'test_dup_999' exists on server (should be True)...")
try:
    res = requests.get(check_url, timeout=10)
    print(f"Response: {res.json()}")
    assert res.json()["exists"] is True, "Expected exists to be True after insertion"
    print("[SUCCESS] Check endpoint verified successfully!")
except Exception as e:
    print(f"Error: {e}")

# Cleanup
DB_HOST = "192.168.11.86"
DB_PORT = "5432"
DB_USER = "admin"
DB_PASS = "Ats@123*"
DB_NAME = "email_service"

try:
    print("\nCleaning up test record...")
    conn = psycopg2.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASS, dbname=DB_NAME)
    cur = conn.cursor()
    cur.execute("DELETE FROM salesmaster WHERE message_id = %s", (data["message_id"],))
    cur.execute("DELETE FROM emails WHERE message_id = %s", (data["message_id"],))
    conn.commit()
    cur.close()
    conn.close()
    print("[SUCCESS] Cleanup finished.")
except Exception as e:
    print(f"Cleanup Error: {e}")
