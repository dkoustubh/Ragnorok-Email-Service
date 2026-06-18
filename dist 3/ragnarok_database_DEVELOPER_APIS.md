# Ragnarok Email & Document Service - Developer API Documentation

This document describes the REST API endpoints exposed by the central server for downstream developers to query, create, invalidate, and analyze email, document, and domain-prompt data.

---

## Service Configuration
*   **Base URL**: `http://192.168.11.86/api/v1`
*   **Interactive Swagger Documentation**: `http://192.168.11.86/docs`
*   **Interactive ReDoc Documentation**: `http://192.168.11.86/redoc`
*   **Authentication**: Currently open (no API key required).

---

## 1. System Health & Liveness
### Get Liveness Status
*   **Method / Path**: `GET /healthz` (Note: Defined at the root path, no version prefix)
*   **Response**:
    ```json
    {
      "status": "ok"
    }
    ```

---

## 2. Client Management
### Create Client
*   **Method / Path**: `POST /api/v1/clients`
*   **Request Body**:
    ```json
    {
      "client_name": "Acme Corp",
      "emails": [
        "legal@acme.com",
        "procurement@acme.com"
      ]
    }
    ```
*   **Response**:
    ```json
    {
      "id": 1,
      "client_name": "Acme Corp"
    }
    ```

### Get Client by Name
*   **Method / Path**: `GET /api/v1/clients/by-name/{client_name}`
*   **Example**: `GET /api/v1/clients/by-name/Acme%20Corp`
*   **Response**:
    ```json
    {
      "id": 1,
      "client_name": "Acme Corp"
    }
    ```

---

## 3. Email Ingestion & Retrieval (Registry)
### Create Email with Nested Documents
*   **Method / Path**: `POST /api/v1/emails`
*   **Request Body**:
    ```json
    {
      "client_name": "Acme Corp",
      "client_emails": [
        "legal@acme.com"
      ],
      "user_name": "Gaurav Yadav",
      "user_email": "gaurav@example.com",
      "email_body_text": "Hello, please review the attached contract.",
      "signature": "Best regards",
      "documents": [
        {
          "document_base64": "JVBERi0xLjQKJSBGYWtlIFBERiBjb250ZW50IGZvciB0ZXN0aW5nCg==",
          "document_type": "pdf",
          "document_name": "contract.pdf",
          "is_valid": true
        }
      ]
    }
    ```
*   **Response**:
    ```json
    {
      "email": {
        "email_table_id": 1,
        "client_id": 1,
        "user_id": 1,
        "email_body_text": "Hello, please review the attached contract.",
        "signature": "Best regards"
      },
      "client": {
        "id": 1,
        "client_name": "Acme Corp"
      },
      "user": {
        "uid": 1,
        "u_name": "Gaurav Yadav",
        "u_mail": "gaurav@example.com"
      },
      "documents": [
        {
          "doc_id": 1,
          "email_table_id": 1,
          "document_type": "pdf",
          "document_name": "contract.pdf",
          "is_valid": true
        }
      ]
    }
    ```

### Get Full Email Payload
*   **Method / Path**: `GET /api/v1/emails/{email_table_id}`
*   **Response**:
    ```json
    {
      "email": {
        "email_table_id": 1,
        "client_id": 1,
        "user_id": 1,
        "email_body_text": "Hello, please review the attached contract.",
        "signature": "Best regards"
      },
      "client": {
        "id": 1,
        "client_name": "Acme Corp"
      },
      "user": {
        "uid": 1,
        "u_name": "Gaurav Yadav",
        "u_mail": "gaurav@example.com"
      },
      "documents": [
        {
          "doc_id": 1,
          "email_table_id": 1,
          "document_type": "pdf",
          "document_name": "contract.pdf",
          "is_valid": true
        }
      ],
      "markdowns": [
        {
          "md_id": 1,
          "email_table_id": 1,
          "doc_id": 1,
          "content_md": "# Contract Summary\nThis contract needs review."
        }
      ]
    }
    ```

---

## 4. Markdown Summaries
### Add Markdown to Email
*   **Method / Path**: `POST /api/v1/emails/{email_table_id}/markdown`
*   **Request Body**:
    ```json
    {
      "content_md": "# Contract Summary\nThis contract needs review.",
      "doc_id": 1
    }
    ```
*   **Response**:
    ```json
    {
      "md_id": 1,
      "email_table_id": 1,
      "doc_id": 1,
      "content_md": "# Contract Summary\nThis contract needs review."
    }
    ```

### Get Markdown by Document ID
*   **Method / Path**: `GET /api/v1/emails/documents/{document_id}/markdown`
*   **Response**:
    ```json
    {
      "md_id": 1,
      "email_table_id": 1,
      "doc_id": 1,
      "content_md": "# Contract Summary\nThis contract needs review."
    }
    ```

---

## 5. Document & Attachment Actions
### Add Document to Email
*   **Method / Path**: `POST /api/v1/emails/{email_table_id}/documents`
*   **Request Body**:
    ```json
    {
      "document_base64": "aGVsbG8gZnJvbSBzZWNvbmQgdGVzdCBkb2N1bWVudA==",
      "document_type": "txt",
      "document_name": "notes.txt",
      "is_valid": true
    }
    ```
*   **Response**:
    ```json
    {
      "doc_id": 2,
      "email_table_id": 1,
      "document_type": "txt",
      "document_name": "notes.txt",
      "is_valid": true
    }
    ```

### List Documents for Email (With Base64 Content)
*   **Method / Path**: `GET /api/v1/emails/{email_table_id}/documents`
*   **Response**:
    ```json
    [
      {
        "doc_id": 1,
        "email_table_id": 1,
        "document_type": "pdf",
        "document_blob_base64": "JVBERi0xLjQKJSBGYWtlIFBERiBjb250ZW50IGZvciB0ZXN0aW5nCg==",
        "document_name": "contract.pdf",
        "is_valid": true
      }
    ]
    ```

### Invalidate Document
*   **Method / Path**: `PATCH /api/v1/documents/{doc_id}/invalidate`
*   **Response**:
    ```json
    {
      "doc_id": 2,
      "email_table_id": 1,
      "document_type": "txt",
      "document_name": "notes.txt",
      "is_valid": false
    }
    ```

### Delete Invalid Documents
*   **Method / Path**: `DELETE /api/v1/documents/delete/invalid`
*   **Response**:
    ```json
    {
      "message": "Success",
      "deleted_count": 1
    }
    ```

---

## 6. Analyses & Prompts
### Create Analysis for Markdown under a Domain
*   **Method / Path**: `POST /api/v1/analyses`
*   **Request Body**:
    ```json
    {
      "md_id": 1,
      "domain_name": "legal",
      "summary": "The agreement contains obligation and liability concerns.",
      "gap_analysis": "Missing indemnity and termination detail.",
      "comparative_analysis": "Compared with standard client template, risk is higher."
    }
    ```
*   **Response**:
    ```json
    {
      "analysis_id": 1,
      "md_id": 1,
      "domain_id": 1,
      "summary": "The agreement contains obligation and liability concerns.",
      "gap_analysis": "Missing indemnity and termination detail.",
      "comparative_analysis": "Compared with standard client template, risk is higher."
    }
    ```

### List Analyses for Markdown
*   **Method / Path**: `GET /api/v1/markdowns/{md_id}/analyses`
*   **Response**:
    ```json
    [
      {
        "analysis_id": 1,
        "md_id": 1,
        "domain_id": 1,
        "summary": "The agreement contains obligation and liability concerns.",
        "gap_analysis": "Missing indemnity and termination detail.",
        "comparative_analysis": "Compared with standard client template, risk is higher."
      }
    ]
    ```

### Create Domain Prompt
*   **Method / Path**: `POST /api/v1/domains`
*   **Request Body**:
    ```json
    {
      "domain_name": "legal",
      "prompt": "You are a legal domain expert. Analyze contracts for risks and compliance."
    }
    ```
*   **Response**:
    ```json
    {
      "domain_id": 1,
      "domain_name": "legal",
      "prompt": "You are a legal domain expert. Analyze contracts for risks and compliance."
    }
    ```

### Get Domain by Name
*   **Method / Path**: `GET /api/v1/domains/{domain_name}`
*   **Example**: `GET /api/v1/domains/legal`
*   **Response**:
    ```json
    {
      "domain_id": 1,
      "domain_name": "legal",
      "prompt": "You are a legal domain expert. Analyze contracts for risks and compliance."
    }
    ```

### List All Domains
*   **Method / Path**: `GET /api/v1/domains`
*   **Response**:
    ```json
    [
      {
        "domain_id": 1,
        "domain_name": "legal",
        "prompt": "You are a legal domain expert. Analyze contracts for risks and compliance."
      }
    ]
    ```
