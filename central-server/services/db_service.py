"""PostgreSQL database service to manage connection, schema creation, metadata, and raw attachment binary storage."""
import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT
from loguru import logger
from app.config import DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME


def init_db():
    """Ensure database and schema exist in PostgreSQL."""
    conn = None
    try:
        # Connect to default postgres DB to check/create the target DB
        conn = psycopg2.connect(
            host=DB_HOST,
            port=DB_PORT,
            user=DB_USER,
            password=DB_PASSWORD,
            dbname="postgres"
        )
        conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,))
            if not cursor.fetchone():
                cursor.execute(f'CREATE DATABASE "{DB_NAME}"')
                logger.info(f"Created database: {DB_NAME}")
    except Exception as e:
        logger.error(f"Error checking/creating PostgreSQL database: {e}")
    finally:
        if conn:
            conn.close()

    # Create schema in target DB
    try:
        conn = get_db_connection()
        with conn.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS emails (
                    id SERIAL PRIMARY KEY,
                    message_id VARCHAR(512) UNIQUE,
                    sender VARCHAR(512),
                    subject TEXT,
                    received_at TIMESTAMP,
                    body TEXT,
                    nas_backup_path VARCHAR(500),
                    processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    recipient VARCHAR(512),
                    receiver VARCHAR(512)
                );
                CREATE TABLE IF NOT EXISTS attachments (
                    id SERIAL PRIMARY KEY,
                    email_id INTEGER REFERENCES emails(id) ON DELETE CASCADE,
                    filename VARCHAR(512),
                    content_type VARCHAR(255) DEFAULT 'application/octet-stream',
                    size INTEGER,
                    content BYTEA
                );
                CREATE TABLE IF NOT EXISTS unified_emails (
                    id SERIAL PRIMARY KEY,
                    message_id VARCHAR(512) UNIQUE,
                    sender VARCHAR(512),
                    recipient VARCHAR(512),
                    receiver VARCHAR(512),
                    subject TEXT,
                    body TEXT,
                    received_at TIMESTAMP,
                    processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    nas_backup_path VARCHAR(500),
                    attachments JSONB
                );
                CREATE TABLE IF NOT EXISTS salesmaster (
                    id SERIAL PRIMARY KEY,
                    message_id VARCHAR(512) UNIQUE,
                    client_name VARCHAR(255),
                    client_companyname VARCHAR(255),
                    client_email VARCHAR(512),
                    salesperson_email VARCHAR(512),
                    subject TEXT,
                    mail_body_txt TEXT,
                    mail_body_json JSONB,
                    received_day_date VARCHAR(20),
                    received_time VARCHAR(20),
                    attachments JSONB,
                    nas_backup_path VARCHAR(500),
                    processed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS salesmaster_attachments (
                    id SERIAL PRIMARY KEY,
                    sales_email_id INTEGER REFERENCES salesmaster(id) ON DELETE CASCADE,
                    filename VARCHAR(512),
                    content_type VARCHAR(255) DEFAULT 'application/octet-stream',
                    size INTEGER,
                    content BYTEA
                );

                -- PDF Developer Registry Tables
                CREATE TABLE IF NOT EXISTS clients_registry (
                    id SERIAL PRIMARY KEY,
                    client_name VARCHAR(255) UNIQUE NOT NULL
                );
                CREATE TABLE IF NOT EXISTS client_emails_registry (
                    id SERIAL PRIMARY KEY,
                    client_id INTEGER REFERENCES clients_registry(id) ON DELETE CASCADE,
                    email VARCHAR(512) UNIQUE NOT NULL
                );
                CREATE TABLE IF NOT EXISTS users_registry (
                    uid SERIAL PRIMARY KEY,
                    client_id INTEGER REFERENCES clients_registry(id) ON DELETE CASCADE,
                    u_name VARCHAR(255),
                    u_mail VARCHAR(512) UNIQUE NOT NULL
                );
                CREATE TABLE IF NOT EXISTS emails_registry (
                    email_table_id SERIAL PRIMARY KEY,
                    client_id INTEGER REFERENCES clients_registry(id) ON DELETE CASCADE,
                    user_id INTEGER REFERENCES users_registry(uid) ON DELETE CASCADE,
                    email_body_text TEXT,
                    signature TEXT,
                    message_id VARCHAR(512) UNIQUE
                );
                CREATE TABLE IF NOT EXISTS documents_registry (
                    doc_id SERIAL PRIMARY KEY,
                    email_table_id INTEGER REFERENCES emails_registry(email_table_id) ON DELETE CASCADE,
                    document_type VARCHAR(255),
                    document_name VARCHAR(512),
                    is_valid BOOLEAN DEFAULT TRUE,
                    document_blob BYTEA
                );
                CREATE TABLE IF NOT EXISTS markdowns_registry (
                    md_id SERIAL PRIMARY KEY,
                    email_table_id INTEGER REFERENCES emails_registry(email_table_id) ON DELETE CASCADE,
                    doc_id INTEGER REFERENCES documents_registry(doc_id) ON DELETE SET NULL,
                    content_md TEXT
                );
                CREATE TABLE IF NOT EXISTS domains_registry (
                    domain_id SERIAL PRIMARY KEY,
                    domain_name VARCHAR(255) UNIQUE NOT NULL,
                    prompt TEXT
                );
                CREATE TABLE IF NOT EXISTS analyses_registry (
                    analysis_id SERIAL PRIMARY KEY,
                    md_id INTEGER REFERENCES markdowns_registry(md_id) ON DELETE CASCADE,
                    domain_id INTEGER REFERENCES domains_registry(domain_id) ON DELETE CASCADE,
                    summary TEXT,
                    gap_analysis TEXT,
                    comparative_analysis TEXT
                );
            """)
            conn.commit()
            # Auto-migrate: add recipient column if it doesn't exist (existing installs)
            cursor.execute("""
                DO $$ BEGIN
                    ALTER TABLE emails ADD COLUMN recipient VARCHAR(512);
                EXCEPTION WHEN duplicate_column THEN NULL;
                END $$;
            """)
            conn.commit()
            # Auto-migrate: add receiver column if it doesn't exist (existing installs)
            cursor.execute("""
                DO $$ BEGIN
                    ALTER TABLE emails ADD COLUMN receiver VARCHAR(512);
                EXCEPTION WHEN duplicate_column THEN NULL;
                END $$;
            """)
            conn.commit()
            # Auto-migrate: add content_type column if it doesn't exist (existing installs)
            cursor.execute("""
                DO $$ BEGIN
                    ALTER TABLE attachments ADD COLUMN content_type VARCHAR(255) DEFAULT 'application/octet-stream';
                EXCEPTION WHEN duplicate_column THEN NULL;
                END $$;
            """)
            conn.commit()
            # Create Index on recipient and receiver columns for optimized search
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_emails_recipient ON emails(recipient);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_emails_receiver ON emails(receiver);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_unified_emails_recipient ON unified_emails(recipient);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_unified_emails_receiver ON unified_emails(receiver);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_salesmaster_client_name ON salesmaster(client_name);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_salesmaster_client_companyname ON salesmaster(client_companyname);")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_salesmaster_salesperson_email ON salesmaster(salesperson_email);")
            conn.commit()

            # Run one-time startup migration of existing salesmaster data to registry
            migrate_existing_salesmaster_data(conn)

            logger.info("PostgreSQL database tables verified/created successfully.")
    except Exception as e:
        logger.error(f"Failed to initialize PostgreSQL schema: {e}")
    finally:
        if conn:
            conn.close()


def migrate_existing_salesmaster_data(conn):
    """One-time startup migration of existing salesmaster records into the new registry tables."""
    try:
        with conn.cursor() as cur:
            # Check if salesmaster exists before querying
            cur.execute("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables 
                    WHERE table_name = 'salesmaster'
                );
            """)
            if not cur.fetchone()[0]:
                return

            # Get all salesmaster emails that are not in emails_registry
            cur.execute("""
                SELECT s.id, s.message_id, s.client_name, s.client_companyname, s.client_email,
                       s.salesperson_email, s.subject, s.mail_body_txt, s.processed_at
                FROM salesmaster s
                WHERE s.message_id IS NOT NULL AND s.message_id NOT IN (
                    SELECT message_id FROM emails_registry WHERE message_id IS NOT NULL
                )
            """)
            emails_to_migrate = cur.fetchall()
            if not emails_to_migrate:
                return
            
            logger.info(f"Found {len(emails_to_migrate)} salesmaster emails to migrate to registry.")
            for row in emails_to_migrate:
                sm_id, message_id, client_name, client_companyname, client_email, salesperson_email, subject, mail_body_txt, processed_at = row
                
                # 1. Insert/get client
                c_name = client_companyname or client_name or "Unknown Client"
                cur.execute("""
                    INSERT INTO clients_registry (client_name) VALUES (%s)
                    ON CONFLICT (client_name) DO UPDATE SET client_name = EXCLUDED.client_name
                    RETURNING id;
                """, (c_name,))
                client_id = cur.fetchone()[0]
                
                # 2. Insert/get client email
                if client_email:
                    cur.execute("""
                        INSERT INTO client_emails_registry (client_id, email) VALUES (%s, %s)
                        ON CONFLICT (email) DO UPDATE SET email = EXCLUDED.email;
                    """, (client_id, client_email))
                
                # 3. Insert/get user
                u_mail = client_email or f"{client_name or 'user'}@unknown.com"
                u_name = client_name or u_mail.split('@')[0]
                cur.execute("""
                    INSERT INTO users_registry (client_id, u_name, u_mail) VALUES (%s, %s, %s)
                    ON CONFLICT (u_mail) DO UPDATE SET u_name = EXCLUDED.u_name
                    RETURNING uid;
                """, (client_id, u_name, u_mail))
                user_id = cur.fetchone()[0]
                
                # 4. Insert email_registry
                cur.execute("""
                    INSERT INTO emails_registry (client_id, user_id, email_body_text, signature, message_id)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (message_id) DO UPDATE SET message_id = EXCLUDED.message_id
                    RETURNING email_table_id;
                """, (client_id, user_id, mail_body_txt or "", "", message_id))
                email_table_id = cur.fetchone()[0]
                
                # 5. Fetch attachments from salesmaster_attachments and migrate them
                cur.execute("""
                    SELECT filename, content_type, size, content
                    FROM salesmaster_attachments
                    WHERE sales_email_id = %s
                """, (sm_id,))
                attachments = cur.fetchall()
                for filename, content_type, size, content in attachments:
                    cur.execute("""
                        INSERT INTO documents_registry (email_table_id, document_type, document_name, is_valid, document_blob)
                        VALUES (%s, %s, %s, %s, %s)
                    """, (email_table_id, content_type or "application/octet-stream", filename, True, psycopg2.Binary(content)))
                    
            conn.commit()
            logger.info(f"Successfully migrated {len(emails_to_migrate)} emails to registry.")
    except Exception as e:
        conn.rollback()
        logger.error(f"Failed to migrate salesmaster data: {e}")


def get_db_connection():
    """Return connection to the target database."""
    return psycopg2.connect(
        host=DB_HOST,
        port=DB_PORT,
        user=DB_USER,
        password=DB_PASSWORD,
        dbname=DB_NAME
    )


def _guess_mime(filename: str) -> str:
    """Guess MIME type from filename extension."""
    import mimetypes
    mime, _ = mimetypes.guess_type(filename)
    return mime or "application/octet-stream"


def parse_date_time(date_str: str) -> tuple[str, str]:
    """Parse date string into uniform ddmmyy and hh:mm:ss format."""
    from datetime import datetime
    import re
    
    # Remove any timezone offset suffix like +05:30 or +00:00 or Z
    clean_date_str = re.sub(r'([+-]\d{2}:?\d{2}|Z)$', '', date_str).strip()
    
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%d-%m-%Y %H:%M:%S",
        "%m/%d/%Y %I:%M:%S %p",
        "%d/%m/%Y %H:%M:%S",
    ]
    dt = None
    for fmt in formats:
        try:
            dt = datetime.strptime(clean_date_str, fmt)
            break
        except ValueError:
            continue
            
    if not dt:
        try:
            import dateutil.parser
            dt = dateutil.parser.parse(date_str)
        except Exception:
            dt = datetime.now()
            
    day_date = dt.strftime("%d%m%y")
    time_str = dt.strftime("%H:%M:%S")
    return day_date, time_str


def parse_sender(sender_str: str) -> tuple[str, str, str]:
    """Extract full email address, local-part (name), and domain first label (company)."""
    import re
    email_addr = sender_str.strip()
    match = re.search(r"<([^>]+)>", sender_str)
    if match:
        email_addr = match.group(1).strip()
        
    client_name = email_addr
    client_companyname = "unknown"
    
    if "@" in email_addr:
        client_name, domain = email_addr.split("@", 1)
        domain_parts = domain.split(".")
        if len(domain_parts) > 1:
            client_companyname = domain_parts[0]
        else:
            client_companyname = domain
            
    return email_addr, client_name, client_companyname


def save_email_to_db(email_data: dict, attachment_bytes: dict[str, bytes], nas_path: str) -> int:
    """Save email and binary attachment data directly into PostgreSQL.
    
    Also populates the salesmaster and salesmaster_attachments tables.
    Returns the email DB ID or -1 on failure.
    """
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            # Insert email metadata and body
            cursor.execute(
                """
                INSERT INTO emails (message_id, sender, subject, received_at, body, nas_backup_path, recipient, receiver)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (message_id) DO UPDATE 
                SET nas_backup_path = EXCLUDED.nas_backup_path,
                    recipient = EXCLUDED.recipient,
                    receiver = EXCLUDED.receiver
                RETURNING id;
                """,
                (
                    email_data.get("id"),
                    email_data.get("from"),
                    email_data.get("subject"),
                    email_data.get("date"),
                    email_data.get("body"),
                    nas_path,
                    email_data.get("recipient"),
                    email_data.get("recipient")
                )
            )
            email_id = cursor.fetchone()[0]

            # Clear existing attachments if any to handle retries/updates cleanly
            cursor.execute("DELETE FROM attachments WHERE email_id = %s", (email_id,))

            # Insert attachments with binary content (BYTEA)
            for filename, data in attachment_bytes.items():
                cursor.execute(
                    """
                    INSERT INTO attachments (email_id, filename, content_type, size, content)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (email_id, filename, _guess_mime(filename), len(data), psycopg2.Binary(data))
                )

            # Serialize attachments as base64 for unified_emails table
            import base64
            import json
            serialized_attachments = []
            for filename, data in attachment_bytes.items():
                mime = _guess_mime(filename)
                b64_content = base64.b64encode(data).decode("utf-8")
                serialized_attachments.append({
                    "filename": filename,
                    "content_type": mime,
                    "size": len(data),
                    "content_base64": b64_content
                })
            
            # Save into unified_emails
            cursor.execute(
                """
                INSERT INTO unified_emails (message_id, sender, recipient, receiver, subject, body, received_at, nas_backup_path, attachments)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (message_id) DO UPDATE
                SET nas_backup_path = EXCLUDED.nas_backup_path,
                    recipient = EXCLUDED.recipient,
                    receiver = EXCLUDED.receiver,
                    attachments = EXCLUDED.attachments
                """,
                (
                    email_data.get("id"),
                    email_data.get("from"),
                    email_data.get("recipient"),
                    email_data.get("recipient"),
                    email_data.get("subject"),
                    email_data.get("body"),
                    email_data.get("date"),
                    nas_path,
                    json.dumps(serialized_attachments)
                )
            )

            # Save into salesmaster and salesmaster_attachments
            client_email, client_name, client_companyname = parse_sender(email_data.get("from", ""))
            salesperson_email = email_data.get("recipient", "") or email_data.get("receiver", "") or ""
            day_date, time_str = parse_date_time(email_data.get("date", ""))
            
            mail_body_txt = email_data.get("body", "")
            mail_body_json_obj = {
                "message_id": email_data.get("id"),
                "sender": email_data.get("from"),
                "recipient": email_data.get("recipient"),
                "subject": email_data.get("subject"),
                "date": email_data.get("date"),
                "body": email_data.get("body")
            }
            mail_body_json_str = json.dumps(mail_body_json_obj)
            
            salesmaster_attachments_meta = []
            for filename, data in attachment_bytes.items():
                salesmaster_attachments_meta.append({
                    "filename": filename,
                    "size": len(data),
                    "content_type": _guess_mime(filename)
                })
                
            cursor.execute(
                """
                INSERT INTO salesmaster (
                    message_id, client_name, client_companyname, client_email, salesperson_email,
                    subject, mail_body_txt, mail_body_json, received_day_date, received_time,
                    attachments, nas_backup_path
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (message_id) DO UPDATE
                SET client_name = EXCLUDED.client_name,
                    client_companyname = EXCLUDED.client_companyname,
                    client_email = EXCLUDED.client_email,
                    salesperson_email = EXCLUDED.salesperson_email,
                    subject = EXCLUDED.subject,
                    mail_body_txt = EXCLUDED.mail_body_txt,
                    mail_body_json = EXCLUDED.mail_body_json,
                    received_day_date = EXCLUDED.received_day_date,
                    received_time = EXCLUDED.received_time,
                    attachments = EXCLUDED.attachments,
                    nas_backup_path = EXCLUDED.nas_backup_path
                RETURNING id;
                """,
                (
                    email_data.get("id"),
                    client_name,
                    client_companyname,
                    client_email,
                    salesperson_email,
                    email_data.get("subject"),
                    mail_body_txt,
                    mail_body_json_str,
                    day_date,
                    time_str,
                    json.dumps(salesmaster_attachments_meta),
                    nas_path
                )
            )
            sales_email_id = cursor.fetchone()[0]
            
            cursor.execute("DELETE FROM salesmaster_attachments WHERE sales_email_id = %s", (sales_email_id,))
            
            for filename, data in attachment_bytes.items():
                cursor.execute(
                    """
                    INSERT INTO salesmaster_attachments (sales_email_id, filename, content_type, size, content)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (sales_email_id, filename, _guess_mime(filename), len(data), psycopg2.Binary(data))
                )

            # Save into normalized registry tables (for developer APIs)
            c_name = client_companyname or client_name or "Unknown Client"
            cursor.execute(
                """
                INSERT INTO clients_registry (client_name) VALUES (%s)
                ON CONFLICT (client_name) DO UPDATE SET client_name = EXCLUDED.client_name
                RETURNING id;
                """,
                (c_name,)
            )
            reg_client_id = cursor.fetchone()[0]
            
            if client_email:
                cursor.execute(
                    """
                    INSERT INTO client_emails_registry (client_id, email) VALUES (%s, %s)
                    ON CONFLICT (email) DO UPDATE SET email = EXCLUDED.email;
                    """,
                    (reg_client_id, client_email)
                )
                
            u_mail = client_email or f"{client_name or 'user'}@unknown.com"
            u_name = client_name or u_mail.split('@')[0]
            cursor.execute(
                """
                INSERT INTO users_registry (client_id, u_name, u_mail) VALUES (%s, %s, %s)
                ON CONFLICT (u_mail) DO UPDATE SET u_name = EXCLUDED.u_name
                RETURNING uid;
                """,
                (reg_client_id, u_name, u_mail)
            )
            reg_user_id = cursor.fetchone()[0]
            
            cursor.execute(
                """
                INSERT INTO emails_registry (client_id, user_id, email_body_text, signature, message_id)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (message_id) DO UPDATE SET
                    client_id = EXCLUDED.client_id,
                    user_id = EXCLUDED.user_id,
                    email_body_text = EXCLUDED.email_body_text,
                    signature = EXCLUDED.signature
                RETURNING email_table_id;
                """,
                (reg_client_id, reg_user_id, mail_body_txt, "", email_data.get("id"))
            )
            reg_email_id = cursor.fetchone()[0]
            
            cursor.execute("DELETE FROM documents_registry WHERE email_table_id = %s", (reg_email_id,))
            for filename, data in attachment_bytes.items():
                cursor.execute(
                    """
                    INSERT INTO documents_registry (email_table_id, document_type, document_name, is_valid, document_blob)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (reg_email_id, _guess_mime(filename), filename, True, psycopg2.Binary(data))
                )

            conn.commit()
            logger.info(f"Successfully saved email and attachments to salesmaster tables (DB ID: {email_id}, Registry ID: {reg_email_id})")
            return reg_email_id
    except Exception as e:
        conn.rollback()
        logger.error(f"Failed to save email/attachments to DB: {e}")
        return -1
    finally:
        conn.close()
