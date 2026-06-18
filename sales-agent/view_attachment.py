import os
import sys
import psycopg2
import subprocess
import tempfile

DB_HOST = "192.168.11.86"
DB_PORT = "5432"
DB_USER = "admin"
DB_PASS = "Ats@123*"
DB_NAME = "email_service"

def list_attachments():
    """List attachments available in both tables."""
    try:
        conn = psycopg2.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASS, dbname=DB_NAME)
        cur = conn.cursor()
        
        print("\n--- Attachments in 'salesmaster_attachments' ---")
        cur.execute("""
            SELECT a.id, a.filename, a.size, e.client_email, e.subject 
            FROM salesmaster_attachments a
            JOIN salesmaster e ON a.sales_email_id = e.id
            ORDER BY a.id DESC LIMIT 20
        """)
        rows = cur.fetchall()
        if not rows:
            print("  No attachments found.")
        for r in rows:
            print(f"  ID: {r[0]} | File: {r[1]} ({r[2]} bytes) | From: {r[3]} | Email Subject: {r[4]}")
            
        print("\n--- Attachments in legacy 'attachments' ---")
        cur.execute("""
            SELECT a.id, a.filename, a.size, e.sender, e.subject 
            FROM attachments a
            JOIN emails e ON a.email_id = e.id
            ORDER BY a.id DESC LIMIT 20
        """)
        rows = cur.fetchall()
        if not rows:
            print("  No attachments found.")
        for r in rows:
            print(f"  ID: {r[0]} | File: {r[1]} ({r[2]} bytes) | From: {r[3]} | Email Subject: {r[4]}")
            
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Error connecting to database: {e}")

def view_attachment(table_choice, attachment_id):
    """Retrieve the binary data of an attachment from PostgreSQL and open it."""
    try:
        conn = psycopg2.connect(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASS, dbname=DB_NAME)
        cur = conn.cursor()
        
        if table_choice == "salesmaster":
            query = "SELECT filename, content FROM salesmaster_attachments WHERE id = %s"
        else:
            query = "SELECT filename, content FROM attachments WHERE id = %s"
            
        cur.execute(query, (attachment_id,))
        row = cur.fetchone()
        
        if not row:
            print(f"[ERROR] Attachment with ID {attachment_id} not found in {table_choice} attachments.")
            return
            
        filename, content_bytes = row
        
        # Create a temp file to store the binary data
        temp_dir = tempfile.gettempdir()
        temp_path = os.path.join(temp_dir, filename)
        
        with open(temp_path, "wb") as f:
            f.write(bytes(content_bytes))
            
        print(f"[SUCCESS] Extracted attachment to: {temp_path}")
        print("Opening file in system default viewer...")
        
        # Open the file based on the OS
        if sys.platform.startswith("darwin"): # Mac
            subprocess.run(["open", temp_path])
        elif sys.platform.startswith("win32") or sys.platform.startswith("cygwin"): # Windows
            os.startfile(temp_path)
        else: # Linux
            subprocess.run(["xdg-open", temp_path])
            
        cur.close()
        conn.close()
    except Exception as e:
        print(f"Error retrieving/opening file: {e}")

if __name__ == "__main__":
    print("=========================================================")
    print("           POSTGRES EMAIL ATTACHMENT EXTRACTOR           ")
    print("=========================================================")
    
    # 1. List latest attachments
    list_attachments()
    
    print("\n---------------------------------------------------------")
    print("Choose the table source:")
    print("  1. salesmaster_attachments (New Sales Ingest)")
    print("  2. attachments (Legacy Ingest)")
    choice = input("Enter choice (1 or 2): ").strip()
    
    table_choice = "salesmaster" if choice == "1" else "legacy"
    
    try:
        att_id = int(input("Enter the Attachment ID to open: ").strip())
        view_attachment(table_choice, att_id)
    except ValueError:
        print("Invalid attachment ID. Exiting.")
