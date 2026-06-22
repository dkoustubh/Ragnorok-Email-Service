# Ragnarok Email Service - Technology Stack Details

Below is the completed technology stack questionnaire with project-specific technologies, versions, and selection rationale.

## 1. TECHNOLOGY STACK DETAILS

### Frontend Technology
- **Technology Name**: Curses-based CLI Telemetry TUI (`windows-curses` on Windows, native `curses` on Unix)
- **Version**: Built-in Python library / `windows-curses` v2.3.2
- **Reason for Selection**: Provides a highly lightweight, resource-efficient, interactive terminal dashboard for client machines without requiring heavy graphical windowing engines or web components. Displays real-time checklists (Outlook status, SQLite status, Ingestion API connectivity), counters, pipeline architecture flows, and live log streaming.

---

### Backend Technology
- **Technology Name**: FastAPI & Uvicorn
- **Version**: FastAPI `0.137.0` / Uvicorn `0.49.0`
- **Reason for Selection**: FastAPI provides ultra-fast asynchronous request handling using Python’s async/await syntax (critical for high-concurrency ingestion). It provides out-of-the-box interactive API documentation (Swagger/ReDoc) and reliable type-safe request parsing with Pydantic.

---

### Programming Language
- **Technology Name**: Python
- **Version**: `3.10+` (Client launcher supports silent local installations of Python `3.10` / `3.11`)
- **Reason for Selection**: Highly portable across platforms (Windows for Outlook COM, macOS/Linux for IMAP), rich ecosystem for email automation libraries, and fast integration with data manipulation and database systems.

---

### Framework
- **Technology Name**: FastAPI
- **Version**: `0.137.0`
- **Reason for Selection**: Standardizes server endpoints for direct agent email ingestion, client domain registrations, prompt-markdown integrations, and status monitoring.

---

### Container Technology
- **Technology Name**: Docker & Docker Compose
- **Version**: Docker Engine `v20.10+` / Docker Compose `v2.0+`
- **Reason for Selection**: Packages the FastAPI servers, Nginx load balancer, and background worker daemons into modular, replicable containers. Allows rapid scaling of web instances (`docker-compose up --scale web=3 -d`) on the central host (`192.168.11.86`).

---

### Web Server
- **Technology Name**: Uvicorn
- **Version**: `0.49.0`
- **Reason for Selection**: Light, fast ASGI server designed to execute asynchronous Python web frameworks like FastAPI with high throughput.

---

### Reverse Proxy
- **Technology Name**: Nginx
- **Version**: `nginx:alpine` image
- **Reason for Selection**: Acts as the entry-point load balancer on host port 80, distributing client agent ingestion requests across multiple local FastAPI web containers in a round-robin format.

---

### Authentication
- **Technology Name**: OAuth 2.0 (Google/Gmail Client API) & Password Authentication
- **Version**: `google-auth-oauthlib==1.4.0`
- **Reason for Selection**: Google OAuth2 secures credentials for the server's Gmail poller. Standard user/password credentials secure access to PostgreSQL registry and RabbitMQ broker nodes.

---

### Cache Technology
- **Technology Name**: None
- **Version**: N/A
- **Reason for Selection**: All transaction dedups and processing metrics are saved in SQLite database files (client) and PostgreSQL tables (server), making a separate caching server unnecessary for the current scope.

---

### Message Queue
- **Technology Name**: RabbitMQ
- **Version**: RabbitMQ Broker (`rabbitmq:latest` / host standalone)
- **Reason for Selection**: Decouples REST API request ingestion from heavy backend processing (NAS saving and DB insertions). Ensures no emails are lost by using durable queues (`email_queue` and downstream `documents` queue) and basic acknowledgement rules (`basic_ack` with `prefetch_count=1`).

---

### Search Engine
- **Technology Name**: None
- **Version**: N/A
- **Reason for Selection**: Database query filters and relational indexes in PostgreSQL are sufficient for locating email and attachment registry records without needing an external indexing engine like Elasticsearch.

---

### Vector Database
- **Technology Name**: None
- **Version**: N/A
- **Reason for Selection**: The project does not currently implement RAG search or embedding storage.

---

### Embedding Model
- **Technology Name**: None
- **Reason for Selection**: N/A

---

### LLM Model
- **Technology Name**: None
- **Reason for Selection**: Classification of emails as "RFQ" is handled deterministically via keyword matching and rapid Levenshtein distance fuzzy logic.

---

### Monitoring Tool
- **Technology Name**: None (Built-in Client Telemetry TUI)
- **Reason for Selection**: Pipeline health diagnostics and metrics are computed locally and shown in the terminal console TUI directly, avoiding external metric dashboard overhead.

---

### Logging Framework
- **Technology Name**: Loguru
- **Version**: `0.7.3`
- **Reason for Selection**: Simplifies logging setup with rotation, retention rules, clean asynchronous file output, and pre-formatted terminal outputs out of the box.

---

### Third-Party Libraries

1. **Library Name**: `pywin32`
   - **Purpose**: Bridges Python to Windows COM Automation interfaces.
   - **Reason for Selection**: Essential for interacting natively with the local Outlook Desktop client inbox on Windows PCs.
2. **Library Name**: `rapidfuzz`
   - **Purpose**: Fuzzy string matching library.
   - **Reason for Selection**: Rapidly scores the similarity between email subject lines/bodies and RFQ keywords to catch spelling variations or slightly different terminology.
3. **Library Name**: `psycopg2-binary`
   - **Purpose**: PostgreSQL database adapter.
   - **Reason for Selection**: Performs relational storage mapping and directly inserts email attachments as binary data block parameters (`BYTEA`).
4. **Library Name**: `pika`
   - **Purpose**: AMQP Python RabbitMQ interface.
   - **Reason for Selection**: Standard library for managing durable connections, channels, declarations, and consumes on the RabbitMQ server.

---

### Other Tools

1. **Tool Name**: `PyInstaller`
   - **Purpose**: Standalone application compilation.
   - **Reason for Selection**: Packages the client daemon python scripts into single executables (`RagnarokSalesAgent.exe`) so non-technical sales staff can run the agent without manual environment setup.
2. **Tool Name**: `WebDAV Protocol`
   - **Purpose**: Remote NAS Server integration.
   - **Reason for Selection**: Stores duplicate physical file structures of bodies and attachments on the remote NAS server (`192.168.11.153:3000`) for backup.

---

## 📊 Project System Flow & Architecture

### System Architecture Diagram
```mermaid
graph TD
    subgraph Client_PCs["🖥️ Client / Sales PCs (Windows, macOS, Linux)"]
        OL["📧 Outlook Desktop / IMAP Server Inbox"]
        SA["⚡ E_Service / Sales Agent Client"]
        LDB["🗄️ Local SQLite DB (Dedup Tracker)"]
    end

    subgraph Central_Server_Stack["🌐 Central Production Server (192.168.11.86)"]
        NG["🛡️ Nginx Reverse Proxy (Port 80)"]
        
        subgraph Web_App_Cluster["FastAPI Web Clusters"]
            API1["FastAPI Instance #1"]
            API2["FastAPI Instance #2"]
            API3["FastAPI Instance #3"]
        end
        
        RMQ["🐇 RabbitMQ Queue (email_queue)"]
        WK["⚙️ Async Python Worker"]
        
        DB["🐘 PostgreSQL Database (BYTEA attachments)"]
        NAS["💾 Remote NAS Server (WebDAV Backup on Port 3000)"]
        
        DOC_Q["📥 RabbitMQ Downstream Queue (documents)"]
    end

    OL -->|"Scan Inbox"| SA
    SA -->|"Check Duplicates"| LDB
    SA -->|"Form POST Request"| NG
    NG -->|"Load Balance"| Web_App_Cluster
    Web_App_Cluster -->|"Base64 Encodes & Publishes"| RMQ
    RMQ -->|"Fair Dispatch (prefetch=1)"| WK
    WK -->|"Saves Metadata & Blobs"| DB
    WK -->|"Backup files"| NAS
    WK -->|"Publish email_table_id"| DOC_Q
    
    style Client_PCs fill:#111,stroke:#6c5ce7,stroke-width:2px,color:#fff
    style Central_Server_Stack fill:#111,stroke:#00cec9,stroke-width:2px,color:#fff
    style Web_App_Cluster fill:#222,stroke:#0984e3,stroke-width:1px,color:#fff
    style SA fill:#6c5ce7,stroke:#fff,color:#fff
    style NG fill:#fdcb6e,stroke:#fff,color:#000
    style RMQ fill:#e17055,stroke:#fff,color:#fff
    style WK fill:#00b894,stroke:#fff,color:#fff
    style DB fill:#0984e3,stroke:#fff,color:#fff
    style NAS fill:#2d3436,stroke:#fff,color:#fff
    style DOC_Q fill:#d63031,stroke:#fff,color:#fff
```

### End-to-End Ingestion Flowchart
```mermaid
flowchart TD
    START(["🚀 System Launch"]) --> SA_START["Sales/Client Agent Starts"]
    START --> CS_START["Central Docker Services Boot up"]

    subgraph Client_Agent_Flow["Client / Sales Agent Loop"]
        SA_START --> SA_LOAD["Load .env Config & Initialize SQLite DB"]
        SA_LOAD --> SA_LOOP["⏰ Scan Loop (Every N Seconds)"]
        SA_LOOP --> READ_MAIL["Retrieve emails (Outlook COM or IMAP)"]
        READ_MAIL --> DEDUP{"Check local SQLite:<br/>Already processed?"}
        DEDUP -->|"Yes"| SKIP["Skip Email"]
        SKIP --> SA_LOOP
        
        DEDUP -->|"No"| DETECT{"RFQ Detected?<br/>(Keywords + Fuzzy rapidfuzz)"}
        DETECT -->|"No"| MARK_SKIP["Insert into SQLite<br/>(status = skipped)"]
        MARK_SKIP --> SA_LOOP
        
        DETECT -->|"Yes"| SUBMIT["📤 HTTP POST Multipart Form to<br/>/api/v1/emails/submit"]
        SUBMIT --> CHECK_RESP{"API response status?"}
        CHECK_RESP -->|"Success (queued)"| MARK_SENT["Insert into SQLite<br/>(status = forwarded)"]
        CHECK_RESP -->|"Failed"| RETRY["Retry on Next Loop"]
        MARK_SENT --> SA_LOOP
        RETRY --> SA_LOOP
    end

    subgraph Central_Server_Flow["Central Server Async Architecture"]
        CS_START --> API_LISTEN["FastAPI listens on Port 8000 via Nginx"]
        CS_START --> WORKER_LISTEN["Python Worker starts consuming email_queue"]
        
        SUBMIT -.->|"Ingest Request"| API_LISTEN
        API_LISTEN -->|"Read Form & Files"| BASE64["Base64 encode attachments"]
        BASE64 -->|"Publish persistent task"| RMQ_PUSH["Push to RabbitMQ email_queue"]
        RMQ_PUSH -->|"Fast Response"| SUBMIT
        
        WORKER_LISTEN -->|"Consume Task"| DECODE["Decode attachment base64 bytes"]
        DECODE -->|"Upload attachments"| NAS_UPLOAD["Backup to Remote NAS (WebDAV)"]
        NAS_UPLOAD -->|"Write metadata + binaries"| PG_SAVE["Save to PostgreSQL (BYTEA blobs)"]
        
        PG_SAVE --> CHECK_DB{"DB Write Success?"}
        CHECK_DB -->|"No"| REQUEUE["Retry later (no basic_ack)"]
        CHECK_DB -->|"Yes"| PUB_DOC["Publish email_table_id to documents queue"]
        PUB_DOC --> ACK["Send basic_ack to RabbitMQ"]
        
        style SUBMIT fill:#6c5ce7,stroke:#fff,color:#fff
        style API_LISTEN fill:#00cec9,stroke:#fff,color:#fff
        style RMQ_PUSH fill:#e17055,stroke:#fff,color:#fff
        style WORKER_LISTEN fill:#00b894,stroke:#fff,color:#fff
        style PG_SAVE fill:#0984e3,stroke:#fff,color:#fff
    end
```

