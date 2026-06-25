"""FastAPI routes — Ingestion + Data Extraction APIs for downstream pipeline consumers."""
import base64
import json
import io
import os
import traceback
import threading
import requests
import psycopg2
from loguru import logger
from typing import List, Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, BackgroundTasks, File, Form, UploadFile, Query, HTTPException
from fastapi.responses import StreamingResponse
from services.email_processor import process_new_emails
from services.rabbitmq_publisher import publish_email_task, publish_to_queue
from services.db_service import get_db_connection, get_ragnarok_db_connection

router = APIRouter(prefix="/api/v1", tags=["emails"])

# ──────────────────────────────────────────────────────────────
#  SUBMIT-EMAIL HELPERS
# ──────────────────────────────────────────────────────────────

# Internal URL for the email creation API (this server's own /api/v1/emails endpoint)
EMAIL_API_BASE = os.getenv("EMAIL_API_BASE", "http://127.0.0.1:8000/api/v1")

# RabbitMQ queue used by the document-processing pipeline
PROCESSING_QUEUE = "document-processing"

# Supported file extensions → normalised type strings
_EXTENSION_MAP = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "doc",
    ".xlsx": "xlsx",
    ".xls": "xls",
    ".csv": "csv",
    ".txt": "txt",
    ".png": "png",
    ".jpg": "jpg",
    ".jpeg": "jpeg",
    ".eml": "eml",
    ".msg": "msg",
}


def normalize_document_type(filename: str) -> str:
    """Derive a normalised document type string from a filename extension."""
    if not filename:
        raise HTTPException(status_code=400, detail="Filename is empty.")
    ext = os.path.splitext(filename)[1].lower()
    doc_type = _EXTENSION_MAP.get(ext)
    if doc_type is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: '{ext}'. Supported: {', '.join(_EXTENSION_MAP.keys())}",
        )
    return doc_type


# ── Thread-safe UI state (single-user processing gate) ───────
_ui_state_lock = threading.Lock()
_ui_state = {
    "status": "idle",
    "message": "",
    "analysis": None,
    "invalid_doc_id": None,
    "active_email_table_id": None,
    "active_md_id": None,
}


def get_ui_state_copy() -> dict:
    """Return a snapshot of the current UI state."""
    with _ui_state_lock:
        return dict(_ui_state)


def set_ui_state(**kwargs):
    """Update one or more UI state fields atomically."""
    with _ui_state_lock:
        _ui_state.update(kwargs)


def ensure_processing_queue_ready():
    """Declare the processing queue so it exists before first publish."""
    try:
        publish_to_queue(PROCESSING_QUEUE, {"_ping": True})
    except Exception:
        logger.warning("Could not ping processing queue — it may not exist yet.")



# ──────────────────────────────────────────────────────────────
#  HEALTH
# ──────────────────────────────────────────────────────────────
@router.get("/health", tags=["system"])
async def health():
    return {"status": "ok", "service": "ragnarok-central-server"}


@router.get("/stats", tags=["system"])
async def stats():
    """Database statistics for monitoring."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM emails")
    total_emails = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM attachments")
    total_att = cur.fetchone()[0]
    cur.execute("SELECT COALESCE(SUM(size),0) FROM attachments")
    total_size = cur.fetchone()[0]
    cur.execute("SELECT COUNT(DISTINCT sender) FROM emails")
    unique_senders = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM emails WHERE processed_at >= CURRENT_DATE")
    today = cur.fetchone()[0]
    cur.close(); conn.close()
    return {
        "total_emails": total_emails,
        "total_attachments": total_att,
        "storage_bytes": total_size,
        "unique_senders": unique_senders,
        "emails_today": today,
    }


# ──────────────────────────────────────────────────────────────
#  EMAIL LISTING & SEARCH  (for downstream pipeline consumers)
# ──────────────────────────────────────────────────────────────
@router.get("/emails")
async def list_emails(
    limit: int = Query(50, ge=1, le=500, description="Max rows to return"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    sender: Optional[str] = Query(None, description="Filter by sender (substring match)"),
    subject: Optional[str] = Query(None, description="Filter by subject (substring match)"),
    date_from: Optional[str] = Query(None, description="Filter emails after this date (YYYY-MM-DD)"),
    date_to: Optional[str] = Query(None, description="Filter emails before this date (YYYY-MM-DD)"),
):
    """List emails with pagination, filtering, and attachment metadata.
    
    Use this as the primary extraction endpoint for downstream pipelines.
    """
    conn = get_db_connection()
    cur = conn.cursor()

    where_clauses = []
    params = []
    if sender:
        where_clauses.append("e.sender ILIKE %s")
        params.append(f"%{sender}%")
    if subject:
        where_clauses.append("e.subject ILIKE %s")
        params.append(f"%{subject}%")
    if date_from:
        where_clauses.append("e.processed_at >= %s::date")
        params.append(date_from)
    if date_to:
        where_clauses.append("e.processed_at <= %s::date + interval '1 day'")
        params.append(date_to)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    # Get total count
    cur.execute(f"SELECT COUNT(*) FROM emails e {where_sql}", params)
    total = cur.fetchone()[0]

    # Get paginated results
    cur.execute(f"""
        SELECT e.id, e.message_id, e.sender, e.subject, e.received_at,
               e.body, e.nas_backup_path, e.processed_at,
               COALESCE(json_agg(json_build_object(
                   'id', a.id, 'filename', a.filename,
                   'content_type', a.content_type, 'size', a.size
               )) FILTER (WHERE a.id IS NOT NULL), '[]') as attachments
        FROM emails e
        LEFT JOIN attachments a ON e.id = a.email_id
        {where_sql}
        GROUP BY e.id
        ORDER BY e.processed_at DESC
        LIMIT %s OFFSET %s
    """, params + [limit, offset])

    rows = cur.fetchall()
    cols = [d[0] for d in cur.description]
    cur.close(); conn.close()

    emails = []
    for row in rows:
        email = dict(zip(cols, row))
        for k in ("processed_at", "received_at"):
            if email.get(k):
                email[k] = str(email[k])
        emails.append(email)

    return {"total": total, "limit": limit, "offset": offset, "emails": emails}


@router.get("/emails/check/{message_id}")
async def check_email_exists(message_id: str):
    """Check if an email with the given message_id exists in salesmaster or emails tables."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT 1 FROM salesmaster WHERE message_id = %s
        UNION
        SELECT 1 FROM emails WHERE message_id = %s
    """, (message_id, message_id))
    exists = cur.fetchone() is not None
    cur.close(); conn.close()
    return {"exists": exists}


# ──────────────────────────────────────────────────────────────
#  ATTACHMENT DOWNLOAD (binary file retrieval)
# ──────────────────────────────────────────────────────────────
@router.get("/attachments/{attachment_id}")
async def get_attachment_meta(attachment_id: int):
    """Get attachment metadata (without binary content)."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT a.id, a.email_id, a.filename, a.content_type, a.size, e.sender, e.subject
        FROM attachments a JOIN emails e ON a.email_id = e.id
        WHERE a.id = %s
    """, (attachment_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        raise HTTPException(status_code=404, detail=f"Attachment ID {attachment_id} not found")
    return {
        "id": row[0], "email_id": row[1], "filename": row[2],
        "content_type": row[3], "size": row[4],
        "email_sender": row[5], "email_subject": row[6],
    }


@router.get("/attachments/{attachment_id}/download")
async def download_attachment(attachment_id: int):
    """Download the raw binary file for an attachment. Returns the actual file."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT filename, content_type, content FROM attachments WHERE id = %s", (attachment_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        raise HTTPException(status_code=404, detail=f"Attachment ID {attachment_id} not found")
    filename, content_type, content = row
    return StreamingResponse(
        io.BytesIO(bytes(content)),
        media_type=content_type or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


@router.get("/emails/{email_id}/attachments")
async def list_email_attachments(email_id: int):
    """List all attachments for a specific email."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, filename, content_type, size FROM attachments WHERE email_id = %s ORDER BY id
    """, (email_id,))
    rows = cur.fetchall()
    cur.close(); conn.close()
    return {
        "email_id": email_id,
        "attachments": [
            {"id": r[0], "filename": r[1], "content_type": r[2], "size": r[3]}
            for r in rows
        ]
    }


# ──────────────────────────────────────────────────────────────
#  SEARCH  (full-text search across subject + body)
# ──────────────────────────────────────────────────────────────
@router.get("/search")
async def search_emails(
    q: str = Query(..., description="Search term (matches subject and body)"),
    limit: int = Query(20, ge=1, le=100),
):
    """Full-text search across email subjects and bodies."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT e.id, e.message_id, e.sender, e.subject,
               e.processed_at, COUNT(a.id) as attachment_count
        FROM emails e
        LEFT JOIN attachments a ON e.id = a.email_id
        WHERE e.subject ILIKE %s OR e.body ILIKE %s
        GROUP BY e.id
        ORDER BY e.processed_at DESC
        LIMIT %s
    """, (f"%{q}%", f"%{q}%", limit))
    rows = cur.fetchall()
    cur.close(); conn.close()
    return {
        "query": q,
        "results": [
            {"id": r[0], "message_id": r[1], "sender": r[2], "subject": r[3],
             "processed_at": str(r[4]) if r[4] else None, "attachment_count": r[5]}
            for r in rows
        ]
    }


# ──────────────────────────────────────────────────────────────
#  SENDERS LIST (unique senders for pipeline mapping)
# ──────────────────────────────────────────────────────────────
@router.get("/senders")
async def list_senders():
    """List all unique senders with their email counts."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT sender, COUNT(*) as email_count,
               MAX(processed_at) as last_email_at
        FROM emails GROUP BY sender ORDER BY email_count DESC
    """)
    rows = cur.fetchall()
    cur.close(); conn.close()
    return {
        "senders": [
            {"sender": r[0], "email_count": r[1], "last_email_at": str(r[2]) if r[2] else None}
            for r in rows
        ]
    }


# ──────────────────────────────────────────────────────────────
#  BATCH EXPORT (for bulk pipeline ingestion)
# ──────────────────────────────────────────────────────────────
@router.get("/export")
async def export_emails(
    since_id: int = Query(0, description="Export emails with ID greater than this (for incremental sync)"),
    limit: int = Query(100, ge=1, le=1000),
):
    """Incremental export endpoint for pipeline consumers.
    
    Use `since_id` to track your last processed ID and fetch only new emails.
    Perfect for ETL jobs, data pipelines, and batch processing.
    """
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT e.id, e.message_id, e.sender, e.subject, e.received_at,
               e.body, e.processed_at,
               COALESCE(json_agg(json_build_object(
                   'id', a.id, 'filename', a.filename,
                   'content_type', a.content_type, 'size', a.size
               )) FILTER (WHERE a.id IS NOT NULL), '[]') as attachments
        FROM emails e
        LEFT JOIN attachments a ON e.id = a.email_id
        WHERE e.id > %s
        GROUP BY e.id
        ORDER BY e.id ASC
        LIMIT %s
    """, (since_id, limit))
    rows = cur.fetchall()
    cols = [d[0] for d in cur.description]
    cur.close(); conn.close()

    emails = []
    max_id = since_id
    for row in rows:
        email = dict(zip(cols, row))
        for k in ("processed_at", "received_at"):
            if email.get(k):
                email[k] = str(email[k])
        emails.append(email)
        max_id = max(max_id, email["id"])

    return {
        "since_id": since_id,
        "max_id": max_id,
        "count": len(emails),
        "has_more": len(emails) == limit,
        "emails": emails,
    }


# ──────────────────────────────────────────────────────────────
#  SALESMASTER CLIENT/DEVELOPER ENDPOINTS
# ──────────────────────────────────────────────────────────────
@router.get("/salesmaster", tags=["salesmaster"])
async def list_salesmaster_emails(
    limit: int = Query(50, ge=1, le=500, description="Max rows to return"),
    offset: int = Query(0, ge=0, description="Pagination offset"),
    client_name: Optional[str] = Query(None, description="Filter by client name (substring match)"),
    client_companyname: Optional[str] = Query(None, description="Filter by client company name (exact match)"),
    salesperson_email: Optional[str] = Query(None, description="Filter by salesperson email (exact match)"),
    date_from: Optional[str] = Query(None, description="Filter emails after this date (format ddmmyy)"),
    date_to: Optional[str] = Query(None, description="Filter emails before this date (format ddmmyy)"),
):
    """Retrieve list of sales master emails with filtering options for downstream developers."""
    conn = get_db_connection()
    cur = conn.cursor()

    where_clauses = []
    params = []
    if client_name:
        where_clauses.append("client_name ILIKE %s")
        params.append(f"%{client_name}%")
    if client_companyname:
        where_clauses.append("client_companyname = %s")
        params.append(client_companyname)
    if salesperson_email:
        where_clauses.append("salesperson_email = %s")
        params.append(salesperson_email)
    if date_from:
        where_clauses.append("received_day_date >= %s")
        params.append(date_from)
    if date_to:
        where_clauses.append("received_day_date <= %s")
        params.append(date_to)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

    # Get total count
    cur.execute(f"SELECT COUNT(*) FROM salesmaster {where_sql}", params)
    total = cur.fetchone()[0]

    # Get paginated results
    cur.execute(f"""
        SELECT id, message_id, client_name, client_companyname, client_email, salesperson_email,
               subject, mail_body_txt, mail_body_json, received_day_date, received_time,
               attachments, nas_backup_path, processed_at
        FROM salesmaster
        {where_sql}
        ORDER BY id DESC
        LIMIT %s OFFSET %s
    """, params + [limit, offset])

    rows = cur.fetchall()
    cols = [d[0] for d in cur.description]
    cur.close(); conn.close()

    emails = []
    for row in rows:
        email = dict(zip(cols, row))
        if email.get("processed_at"):
            email["processed_at"] = str(email["processed_at"])
        emails.append(email)

    return {"total": total, "limit": limit, "offset": offset, "emails": emails}


@router.get("/salesmaster/{id}", tags=["salesmaster"])
async def get_salesmaster_email(id: int):
    """Retrieve a single sales master email by ID with full details."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT id, message_id, client_name, client_companyname, client_email, salesperson_email,
               subject, mail_body_txt, mail_body_json, received_day_date, received_time,
               attachments, nas_backup_path, processed_at
        FROM salesmaster
        WHERE id = %s
    """, (id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        raise HTTPException(status_code=404, detail=f"Salesmaster Email ID {id} not found")
        
    cols = [
        "id", "message_id", "client_name", "client_companyname", "client_email", "salesperson_email",
        "subject", "mail_body_txt", "mail_body_json", "received_day_date", "received_time",
        "attachments", "nas_backup_path", "processed_at"
    ]
    email = dict(zip(cols, row))
    if email.get("processed_at"):
        email["processed_at"] = str(email["processed_at"])
    return email


@router.get("/salesmaster/attachments/{attachment_id}/download", tags=["salesmaster"])
async def download_salesmaster_attachment(attachment_id: int):
    """Download the raw binary file for a salesmaster attachment."""
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("SELECT filename, content_type, content FROM salesmaster_attachments WHERE id = %s", (attachment_id,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row:
        raise HTTPException(status_code=404, detail=f"Salesmaster Attachment ID {attachment_id} not found")
        
    filename, content_type, content = row
    return StreamingResponse(
        io.BytesIO(bytes(content)),
        media_type=content_type or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


# ──────────────────────────────────────────────────────────────
#  INGESTION ENDPOINTS (existing)
# ──────────────────────────────────────────────────────────────
@router.post("/emails/fetch", tags=["ingestion"])
async def fetch_emails_gmail(background_tasks: BackgroundTasks):
    """Trigger Gmail API email fetch cycle in the background."""
    background_tasks.add_task(process_new_emails)
    return {"message": "Email fetch triggered"}


@router.get("/emails/fetch/sync", tags=["ingestion"])
async def fetch_emails_sync():
    """Synchronous Gmail API email fetch — returns count."""
    count = process_new_emails()
    return {"processed": count}


@router.post("/emails/submit", tags=["ingestion"])
async def submit_email(
    message_id: str = Form(...),
    sender: str = Form(...),
    subject: str = Form(default=""),
    date: str = Form(...),
    body: str = Form(default=""),
    recipient: str = Form(default=""),
    attachments: List[UploadFile] = File(default=[])
):
    """Direct ingestion from Sales Agent — accepts email + attachments, queues to RabbitMQ."""
    email_data = {
        "id": message_id,
        "from": sender,
        "subject": subject,
        "date": date,
        "body": body,
        "recipient": recipient,
        "attachments": [{"filename": att.filename, "size": 0} for att in attachments]
    }
    att_encoded = {}
    for att in attachments:
        content = await att.read()
        att_encoded[att.filename] = base64.b64encode(content).decode("utf-8")
    publish_email_task(email_data, att_encoded)
    return {
        "status": "queued",
        "message_id": message_id,
        "subject": subject,
        "attachments_count": len(attachments)
    }


# ──────────────────────────────────────────────────────────────
#  DEVELOPER API SCHEMAS & MODELS (Registry-based)
# ──────────────────────────────────────────────────────────────
class ClientCreate(BaseModel):
    client_name: str
    emails: Optional[List[str]] = None

class ClientResponse(BaseModel):
    id: int
    client_name: str

class ClientByNameResponse(BaseModel):
    id: int
    client_name: str

class DocumentCreate(BaseModel):
    document_base64: str
    document_type: str
    document_name: str
    is_valid: bool = True

class DocumentResponse(BaseModel):
    doc_id: int
    email_table_id: int
    document_type: str
    document_name: str
    is_valid: bool

class DocumentListResponse(BaseModel):
    doc_id: int
    email_table_id: int
    document_type: str
    document_blob_base64: str
    document_name: str
    is_valid: bool

class EmailCreate(BaseModel):
    client_name: str
    client_emails: List[str]
    user_name: str
    user_email: str
    email_body_text: str
    signature: str
    documents: Optional[List[DocumentCreate]] = None

class EmailResponseInner(BaseModel):
    email_table_id: int
    client_id: int
    user_id: int
    email_body_text: str
    signature: str

class ClientResponseInner(BaseModel):
    id: int
    client_name: str

class UserResponseInner(BaseModel):
    uid: int
    u_name: str
    u_mail: str

class EmailCreateResponse(BaseModel):
    email: EmailResponseInner
    client: ClientResponseInner
    user: UserResponseInner
    documents: List[DocumentResponse]

class MarkdownCreate(BaseModel):
    content_md: str
    doc_id: Optional[int] = None

class MarkdownResponse(BaseModel):
    md_id: int
    email_table_id: int
    doc_id: Optional[int]
    content_md: str

class EmailGetResponse(BaseModel):
    email: EmailResponseInner
    client: ClientResponseInner
    user: UserResponseInner
    documents: List[DocumentResponse]
    markdowns: List[MarkdownResponse]

class AnalysisCreate(BaseModel):
    md_id: int
    domain_name: str
    summary: str
    gap_analysis: str
    comparative_analysis: str
    domain_prompt: Optional[str] = None

class AnalysisResponse(BaseModel):
    analysis_id: int
    md_id: int
    domain_id: int
    summary: str
    gap_analysis: str
    comparative_analysis: str

class DomainCreate(BaseModel):
    domain_name: str
    prompt: str

class DomainResponse(BaseModel):
    domain_id: int
    domain_name: str
    prompt: str


# ──────────────────────────────────────────────────────────────
#  DEVELOPER ENDPOINTS (Registry-based)
# ──────────────────────────────────────────────────────────────
@router.post("/clients", response_model=ClientResponse, tags=["clients"])
async def create_client(client: ClientCreate):
    conn = get_ragnarok_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO clients (client_name) VALUES (%s)
                ON CONFLICT (client_name) DO UPDATE SET client_name = EXCLUDED.client_name
                RETURNING id, client_name;
            """, (client.client_name,))
            row = cur.fetchone()
            client_id = row[0]
            client_name_val = row[1]
            
            if client.emails:
                for email in client.emails:
                    cur.execute("""
                        INSERT INTO client_emails (client_id, email) VALUES (%s, %s)
                        ON CONFLICT (email) DO NOTHING;
                    """, (client_id, email))
            conn.commit()
            return {"id": client_id, "client_name": client_name_val}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.get("/clients/by-name/{client_name}", response_model=ClientByNameResponse, tags=["clients"])
async def get_client_by_name(client_name: str):
    conn = get_ragnarok_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, client_name FROM clients WHERE client_name = %s", (client_name,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Client not found")
            return {"id": row[0], "client_name": row[1]}
    finally:
        conn.close()


@router.post("/emails", response_model=EmailCreateResponse, tags=["emails_registry"])
async def create_email_registry(email_req: EmailCreate):
    conn = get_ragnarok_db_connection()
    try:
        with conn.cursor() as cur:
            # 1. client
            cur.execute("""
                INSERT INTO clients (client_name) VALUES (%s)
                ON CONFLICT (client_name) DO UPDATE SET client_name = EXCLUDED.client_name
                RETURNING id, client_name;
            """, (email_req.client_name,))
            row = cur.fetchone()
            client_id = row[0]
            client_name_val = row[1]
            
            # 2. client emails
            for email in email_req.client_emails:
                cur.execute("""
                    INSERT INTO client_emails (client_id, email) VALUES (%s, %s)
                    ON CONFLICT (email) DO NOTHING;
                """, (client_id, email))
                
            # 3. user
            cur.execute("""
                INSERT INTO users (u_name, u_mail) VALUES (%s, %s)
                ON CONFLICT (u_mail) DO UPDATE SET u_name = EXCLUDED.u_name
                RETURNING uid, u_name, u_mail;
            """, (email_req.user_name, email_req.user_email))
            user_row = cur.fetchone()
            uid = user_row[0]
            u_name = user_row[1]
            u_mail = user_row[2]
            
            # 4. email record
            cur.execute("""
                INSERT INTO emails (client_id, user_id, email_body_text, signature)
                VALUES (%s, %s, %s, %s)
                RETURNING email_table_id, client_id, user_id, email_body_text, signature;
            """, (client_id, uid, email_req.email_body_text, email_req.signature))
            email_row = cur.fetchone()
            email_table_id = email_row[0]
            
            email_inner = {
                "email_table_id": email_row[0],
                "client_id": email_row[1],
                "user_id": email_row[2],
                "email_body_text": email_row[3],
                "signature": email_row[4]
            }
            
            # 5. documents
            documents_res = []
            if email_req.documents:
                for doc in email_req.documents:
                    try:
                        doc_bytes = base64.b64decode(doc.document_base64)
                    except Exception:
                        raise HTTPException(status_code=400, detail="Invalid base64 encoding in document")
                        
                    cur.execute("""
                        INSERT INTO documents (email_table_id, document_type, document_name, is_valid, document_blob)
                        VALUES (%s, %s, %s, %s, %s)
                        RETURNING doc_id, email_table_id, document_type, document_name, is_valid;
                    """, (email_table_id, doc.document_type, doc.document_name, doc.is_valid, psycopg2.Binary(doc_bytes)))
                    doc_row = cur.fetchone()
                    documents_res.append({
                        "doc_id": doc_row[0],
                        "email_table_id": doc_row[1],
                        "document_type": doc_row[2],
                        "document_name": doc_row[3],
                        "is_valid": doc_row[4]
                    })
            
            conn.commit()

            # Publish to document-processing queue for downstream pipeline
            try:
                publish_to_queue("document-processing", {"email_table_id": email_table_id})
            except Exception as q_ex:
                logger.warning(f"Failed to publish to document-processing queue: {q_ex}")

            return {
                "email": email_inner,
                "client": {"id": client_id, "client_name": client_name_val},
                "user": {"uid": uid, "u_name": u_name, "u_mail": u_mail},
                "documents": documents_res
            }
    except HTTPException as he:
        conn.rollback()
        raise he
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.post("/emails/{email_table_id}/markdown", response_model=MarkdownResponse, tags=["emails_registry"])
async def add_markdown_to_email(email_table_id: int, markdown_req: MarkdownCreate):
    conn = get_ragnarok_db_connection()
    try:
        with conn.cursor() as cur:
            # check if email exists
            cur.execute("SELECT 1 FROM emails WHERE email_table_id = %s", (email_table_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Email not found")
                
            # insert markdown
            cur.execute("""
                INSERT INTO markdown_contents (email_table_id, doc_id, content_md)
                VALUES (%s, %s, %s)
                RETURNING md_id, email_table_id, doc_id, content_md;
            """, (email_table_id, markdown_req.doc_id, markdown_req.content_md))
            row = cur.fetchone()
            conn.commit()
            return {
                "md_id": row[0],
                "email_table_id": row[1],
                "doc_id": row[2],
                "content_md": row[3]
            }
    except HTTPException as he:
        conn.rollback()
        raise he
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.get("/emails/{email_table_id}", response_model=EmailGetResponse, tags=["emails_registry"])
async def get_full_email_registry(email_table_id: int):
    conn = get_ragnarok_db_connection()
    try:
        with conn.cursor() as cur:
            # 1. Fetch email
            cur.execute("""
                SELECT email_table_id, client_id, user_id, email_body_text, signature 
                FROM emails WHERE email_table_id = %s
            """, (email_table_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Email not found")
                
            email_inner = {
                "email_table_id": row[0],
                "client_id": row[1],
                "user_id": row[2],
                "email_body_text": row[3],
                "signature": row[4]
            }
            client_id = row[1]
            user_id = row[2]
            
            # 2. Fetch client
            cur.execute("SELECT id, client_name FROM clients WHERE id = %s", (client_id,))
            client_row = cur.fetchone()
            client_inner = {
                "id": client_row[0] if client_row else client_id,
                "client_name": client_row[1] if client_row else "Unknown"
            }
            
            # 3. Fetch user
            cur.execute("SELECT uid, u_name, u_mail FROM users WHERE uid = %s", (user_id,))
            user_row = cur.fetchone()
            user_inner = {
                "uid": user_row[0] if user_row else user_id,
                "u_name": user_row[1] if user_row else "Unknown",
                "u_mail": user_row[2] if user_row else "unknown@unknown.com"
            }
            
            # 4. Fetch documents
            cur.execute("""
                SELECT doc_id, email_table_id, document_type, document_name, is_valid 
                FROM documents WHERE email_table_id = %s ORDER BY doc_id
            """, (email_table_id,))
            doc_rows = cur.fetchall()
            documents_res = [
                {
                    "doc_id": r[0],
                    "email_table_id": r[1],
                    "document_type": r[2],
                    "document_name": r[3],
                    "is_valid": r[4]
                }
                for r in doc_rows
            ]
            
            # 5. Fetch markdowns
            cur.execute("""
                SELECT md_id, email_table_id, doc_id, content_md 
                FROM markdown_contents WHERE email_table_id = %s ORDER BY md_id
            """, (email_table_id,))
            md_rows = cur.fetchall()
            markdowns_res = [
                {
                    "md_id": r[0],
                    "email_table_id": r[1],
                    "doc_id": r[2],
                    "content_md": r[3]
                }
                for r in md_rows
            ]
            
            return {
                "email": email_inner,
                "client": client_inner,
                "user": user_inner,
                "documents": documents_res,
                "markdowns": markdowns_res
            }
    finally:
        conn.close()


@router.post("/emails/{email_table_id}/documents", response_model=DocumentResponse, tags=["documents_registry"])
async def add_document_to_email_registry(email_table_id: int, doc_req: DocumentCreate):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            # check if email exists
            cur.execute("SELECT 1 FROM emails_registry WHERE email_table_id = %s", (email_table_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Email not found")
                
            try:
                doc_bytes = base64.b64decode(doc_req.document_base64)
            except Exception:
                raise HTTPException(status_code=400, detail="Invalid base64 encoding in document")
                
            cur.execute("""
                INSERT INTO documents_registry (email_table_id, document_type, document_name, is_valid, document_blob)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING doc_id, email_table_id, document_type, document_name, is_valid;
            """, (email_table_id, doc_req.document_type, doc_req.document_name, doc_req.is_valid, psycopg2.Binary(doc_bytes)))
            row = cur.fetchone()
            conn.commit()
            return {
                "doc_id": row[0],
                "email_table_id": row[1],
                "document_type": row[2],
                "document_name": row[3],
                "is_valid": row[4]
            }
    except HTTPException as he:
        conn.rollback()
        raise he
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.get("/emails/{email_table_id}/documents", response_model=List[DocumentListResponse], tags=["documents_registry"])
async def list_documents_for_email_registry(email_table_id: int):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            # check if email exists
            cur.execute("SELECT 1 FROM emails_registry WHERE email_table_id = %s", (email_table_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Email not found")
                
            cur.execute("""
                SELECT doc_id, email_table_id, document_type, document_name, is_valid, document_blob 
                FROM documents_registry WHERE email_table_id = %s ORDER BY doc_id
            """, (email_table_id,))
            rows = cur.fetchall()
            
            res = []
            for r in rows:
                b64_content = base64.b64encode(bytes(r[5])).decode("utf-8") if r[5] else ""
                res.append({
                    "doc_id": r[0],
                    "email_table_id": r[1],
                    "document_type": r[2],
                    "document_blob_base64": b64_content,
                    "document_name": r[3],
                    "is_valid": r[4]
                })
            return res
    finally:
        conn.close()


@router.get("/emails/documents/{document_id}/markdown", response_model=MarkdownResponse, tags=["markdowns_registry"])
async def get_markdown_by_document_id(document_id: int):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT md_id, email_table_id, doc_id, content_md 
                FROM markdowns_registry WHERE doc_id = %s
                LIMIT 1
            """, (document_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Markdown not found for document ID")
            return {
                "md_id": row[0],
                "email_table_id": row[1],
                "doc_id": row[2],
                "content_md": row[3]
            }
    finally:
        conn.close()


@router.patch("/documents/{doc_id}/invalidate", response_model=DocumentResponse, tags=["documents_registry"])
async def invalidate_document(doc_id: int):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE documents_registry SET is_valid = FALSE 
                WHERE doc_id = %s
                RETURNING doc_id, email_table_id, document_type, document_name, is_valid;
            """, (doc_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Document not found")
            conn.commit()
            return {
                "doc_id": row[0],
                "email_table_id": row[1],
                "document_type": row[2],
                "document_name": row[3],
                "is_valid": row[4]
            }
    except HTTPException as he:
        conn.rollback()
        raise he
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.delete("/documents/delete/invalid", tags=["documents_registry"])
async def delete_invalid_documents():
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM documents_registry WHERE is_valid = FALSE")
            deleted = cur.rowcount
            conn.commit()
            return {"message": "Success", "deleted_count": deleted}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.post("/analyses", response_model=AnalysisResponse, tags=["analyses"])
async def create_analysis(req: AnalysisCreate):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            # check if markdown exists
            cur.execute("SELECT 1 FROM markdowns_registry WHERE md_id = %s", (req.md_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Markdown record not found")
                
            # get or create domain
            prompt = req.domain_prompt or f"You are a {req.domain_name} domain expert."
            cur.execute("""
                INSERT INTO domains_registry (domain_name, prompt) VALUES (%s, %s)
                ON CONFLICT (domain_name) DO UPDATE SET domain_name = EXCLUDED.domain_name
                RETURNING domain_id;
            """, (req.domain_name, prompt))
            domain_id = cur.fetchone()[0]
            
            # insert analysis
            cur.execute("""
                INSERT INTO analyses_registry (md_id, domain_id, summary, gap_analysis, comparative_analysis)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING analysis_id, md_id, domain_id, summary, gap_analysis, comparative_analysis;
            """, (req.md_id, domain_id, req.summary, req.gap_analysis, req.comparative_analysis))
            row = cur.fetchone()
            conn.commit()
            return {
                "analysis_id": row[0],
                "md_id": row[1],
                "domain_id": row[2],
                "summary": row[3],
                "gap_analysis": row[4],
                "comparative_analysis": row[5]
            }
    except HTTPException as he:
        conn.rollback()
        raise he
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.get("/markdowns/{md_id}/analyses", response_model=List[AnalysisResponse], tags=["analyses"])
async def list_analyses_for_markdown(md_id: int):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT analysis_id, md_id, domain_id, summary, gap_analysis, comparative_analysis 
                FROM analyses_registry WHERE md_id = %s ORDER BY analysis_id
            """, (md_id,))
            rows = cur.fetchall()
            return [
                {
                    "analysis_id": r[0],
                    "md_id": r[1],
                    "domain_id": r[2],
                    "summary": r[3],
                    "gap_analysis": r[4],
                    "comparative_analysis": r[5]
                }
                for r in rows
            ]
    finally:
        conn.close()


@router.post("/domains", response_model=DomainResponse, tags=["domains"])
async def create_domain(domain: DomainCreate):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO domains_registry (domain_name, prompt) VALUES (%s, %s)
                ON CONFLICT (domain_name) DO UPDATE SET prompt = EXCLUDED.prompt
                RETURNING domain_id, domain_name, prompt;
            """, (domain.domain_name, domain.prompt))
            row = cur.fetchone()
            conn.commit()
            return {
                "domain_id": row[0],
                "domain_name": row[1],
                "prompt": row[2]
            }
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        conn.close()


@router.get("/domains/{domain_name}", response_model=DomainResponse, tags=["domains"])
async def get_domain_by_name(domain_name: str):
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT domain_id, domain_name, prompt FROM domains_registry WHERE domain_name = %s", (domain_name,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Domain not found")
            return {
                "domain_id": row[0],
                "domain_name": row[1],
                "prompt": row[2]
            }
    finally:
        conn.close()


@router.get("/domains", response_model=List[DomainResponse], tags=["domains"])
async def list_all_domains():
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT domain_id, domain_name, prompt FROM domains_registry ORDER BY domain_id")
            rows = cur.fetchall()
            return [
                {
                    "domain_id": r[0],
                    "domain_name": r[1],
                    "prompt": r[2]
                }
                for r in rows
            ]
    finally:
        conn.close()


# ──────────────────────────────────────────────────────────────
#  SUBMIT-EMAIL (UI-facing multipart upload endpoint)
# ──────────────────────────────────────────────────────────────
@router.post("/submit-email", tags=["emails"])
async def submit_email(
    client_name: str = Form(...),
    client_emails: str = Form(""),
    user_name: str = Form(...),
    user_email: str = Form(...),
    email_body_text: str = Form(...),
    signature: str = Form(""),
    files: List[UploadFile] = File(...),
):
    """Accept a multipart form upload from the UI, create an email record
    via the internal API, and publish to the processing queue."""

    # ── Guard: only one upload at a time ──────────────────────
    current_state = get_ui_state_copy()
    if current_state["status"] in ("uploading", "processing"):
        raise HTTPException(
            status_code=409,
            detail="Another document is already being processed. Please wait until it completes.",
        )

    ensure_processing_queue_ready()

    set_ui_state(
        status="uploading",
        message="Uploading document...",
        analysis=None,
        invalid_doc_id=None,
        active_email_table_id=None,
        active_md_id=None,
    )

    # ── Read and validate uploaded files ──────────────────────
    documents = []
    try:
        for f in files:
            content = await f.read()
            document_type = normalize_document_type(f.filename)
            documents.append({
                "document_base64": base64.b64encode(content).decode("utf-8"),
                "document_type": document_type,
                "document_name": f.filename,
                "is_valid": True,
            })
    except HTTPException:
        set_ui_state(
            status="error",
            message="The uploaded file type is not supported.",
        )
        raise
    except Exception as e:
        set_ui_state(
            status="error",
            message="Failed to read the uploaded file(s).",
        )
        raise HTTPException(
            status_code=500,
            detail=f"Failed to read uploaded files: {str(e)}",
        )

    # ── Build payload for internal email-creation API ─────────
    payload = {
        "client_name": client_name,
        "client_emails": [e.strip() for e in client_emails.split(",") if e.strip()],
        "user_name": user_name,
        "user_email": user_email,
        "email_body_text": email_body_text,
        "signature": signature,
        "documents": documents,
    }

    # ── Call the internal /api/v1/emails endpoint ─────────────
    try:
        email_resp = requests.post(
            f"{EMAIL_API_BASE}/emails",
            json=payload,
            timeout=60,
        )
        email_resp.raise_for_status()
        email_data = email_resp.json()
    except requests.HTTPError:
        try:
            error_body = email_resp.json()
        except Exception:
            error_body = email_resp.text
        set_ui_state(
            status="error",
            message="We could not create the email record for this document.",
        )
        raise HTTPException(
            status_code=email_resp.status_code,
            detail={
                "message": "Email creation API returned an error",
                "downstream_response": error_body,
            },
        )
    except Exception as e:
        set_ui_state(
            status="error",
            message="The email service is not reachable right now.",
        )
        raise HTTPException(
            status_code=502,
            detail=f"Failed to call email creation API: {str(e)}",
        )

    # ── Extract email_table_id from response ──────────────────
    try:
        email_table_id = email_data["email"]["email_table_id"]
    except KeyError:
        set_ui_state(
            status="error",
            message="The email service returned an unexpected response.",
        )
        raise HTTPException(
            status_code=500,
            detail={
                "message": "Email API response missing email_table_id",
                "response": email_data,
            },
        )

    # ── Publish to processing queue (retry once) ──────────────
    try:
        publish_to_queue(PROCESSING_QUEUE, {"email_table_id": email_table_id})
    except Exception:
        try:
            publish_to_queue(PROCESSING_QUEUE, {"email_table_id": email_table_id})
        except Exception as e:
            traceback.print_exc()
            set_ui_state(
                status="error",
                message="The document was uploaded, but processing could not be started.",
                active_email_table_id=email_table_id,
            )
            raise HTTPException(
                status_code=500,
                detail={
                    "message": "Email was created, but queue publish failed",
                    "email_table_id": email_table_id,
                    "error_type": type(e).__name__,
                    "error": repr(e),
                },
            )

    # ── Success ───────────────────────────────────────────────
    set_ui_state(
        status="processing",
        message="Processing document and waiting for validation/analysis...",
        active_email_table_id=email_table_id,
    )

    return {
        "message": "Upload accepted. Processing has started.",
        "status": "processing",
    }
