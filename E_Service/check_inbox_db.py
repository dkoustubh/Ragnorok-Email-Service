import psycopg2

DB_HOST = "192.168.11.86"
DB_PORT = "5432"
DB_USER = "admin"
DB_PASS = "Ats@123*"
DB_NAME = "email_service"

try:
    print(f"Connecting to Postgres at {DB_HOST}...")
    conn = psycopg2.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASS, dbname=DB_NAME)
    cur = conn.cursor()
    
    print("\n--- Columns in Table 'unified_emails' ---")
    cur.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_name = 'unified_emails'")
    cols = cur.fetchall()
    for c in cols:
        print(f"  {c[0]} ({c[1]})")
        
    print("\n--- Row Count in Table 'unified_emails' ---")
    cur.execute("SELECT COUNT(*) FROM unified_emails")
    cnt = cur.fetchone()[0]
    print(f"Total Rows: {cnt}")
    
    cur.close()
    conn.close()
except Exception as e:
    print(f"Error: {e}")
