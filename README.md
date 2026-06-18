# ⚡ Ragnarok Email Service

> Production-ready, high-performance **RFQ (Request for Quotation)** email ingestion and processing system. Dynamically captures RFQ emails from sales clients, routes them asynchronously via **RabbitMQ**, persists them to a central **PostgreSQL** registry, archives attachments on a **remote NAS**, and broadcasts generated registry IDs for downstream service triggers.

---

## 📋 Table of Contents

- [System Architecture](#system-architecture)
- [Project Flowcharts](#project-flowcharts)
  - [End-to-End Ingestion Flow](#end-to-end-ingestion-flow)
  - [RFQ Fuzzy Detection Logic](#rfq-fuzzy-detection-logic)
- [Component Details](#component-details)
- [Folder Structure](#folder-structure)
- [Tech Stack](#tech-stack)
- [How to Clone and Run](#how-to-clone-and-run)
  - [Step 1: Clone the Repository](#step-1-clone-the-repository)
  - [Step 2: Setup and Deploy Central Server (Docker Compose)](#step-2-setup-and-deploy-central-server-docker-compose)
  - [Step 3: Setup and Run Client Agent (E_Service)](#step-3-setup-and-run-client-agent-e_service)
- [Developer API Reference](#developer-api-reference)
- [Database Schema & Storage Format](#database-schema--storage-format)

---

## System Architecture

The Ragnarok Email Service uses a decoupled, event-driven architecture designed to handle concurrent ingestion bursts and guarantee message delivery even during database or network failures.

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

---

## Project Flowcharts

### End-to-End Ingestion Flow

The pipeline uses non-blocking HTTP ingestion, message persistence, async database writing, and automatic RabbitMQ connection recovery if the downstream broker goes offline:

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

### RFQ Fuzzy Detection Logic

To match subject lines and bodies accurately without missing edge cases, the detection engine combines exact keyword matching and fuzzy string matching:

```mermaid
flowchart LR
    INPUT["Email Subject + Body"] --> LOWER["Convert to lowercase"]
    LOWER --> EXACT{"Exact keyword<br/>match?"}
    EXACT -->|"Yes"| RFQ["✅ RFQ Detected"]
    EXACT -->|"No"| FUZZY{"Fuzzy match<br/>score ≥ 80?"}
    FUZZY -->|"Yes"| RFQ
    FUZZY -->|"No"| NOT["❌ Not RFQ"]

    style RFQ fill:#00d2ff,stroke:#fff,color:#000
    style NOT fill:#e94560,stroke:#fff,color:#fff
```

**Monitored Keywords:** `rfq`, `request for quotation`, `request for quote`, `quotation request`, `price inquiry`, `price enquiry`, `quote request`, `bid request`, `tender`

---

## Component Details

### 1. Client / Sales Agent (`sales-agent` & `E_Service`)

- **Outlook COM Client**: Bridges with local Microsoft Outlook Desktop to read the inbox natively.
- **Cross-Platform IMAP Client**: Directly connects to Office 365 or Gmail via SSL protocols to run on Linux and macOS without Outlook.
- **SQLite Local Repository**: Local datastore using WAL mode to log processed messages and prevent redundant submissions.
- **Interactive Telemetry TUI**: An advanced dashboard showcasing connection diagnostics, check-lists, ingestion metrics, and live log streaming.

### 2. Central Server (`central-server`)

- **FastAPI Ingest API**: Receives HTTP multipart forms from agents, serializes attachment files, and submits them to RabbitMQ.
- **RabbitMQ Broker**: Distributes persistent tasks to workers via a fair dispatch queue.
- **Worker Daemon**: Deconstructs base64 emails, backups to NAS, stores primary registry records to Postgres, and propagates completion events.
- **PostgreSQL Database**: Serves as the central registry, saving metadata and full binary attachment files (`BYTEA`) directly.
- **NAS Backup**: WebDAV helper uploading raw directories for offline backup.

---

## Folder Structure

```
Ragnarok Email Service/
│
├── 📄 README.md                        # Documentation and Setup instructions
├── 📄 .gitignore                       # Ignored credentials, env, and database files
├── 📦 E_Service.zip                    # Distribution archive of the client agent
│
├── 📂 E_Service/                       # Lightweight Client Agent (Distribution copy)
│   ├── main.py                        # Client polling loop & TUI
│   ├── outlook_client.py              # COM & IMAP email fetching
│   ├── repository.py                  # Local SQLite tracker
│   ├── settings.py                    # Environment settings loader
│   ├── requirements.txt               # Dependencies
│   └── run_agent.bat                  # Auto-bootstrap batch script
│
├── 📂 sales-agent/                    # Core Client Agent (Development copy)
│   ├── main.py                        # Entry point
│   ├── requirements.txt               # Dependencies
│   ├── .env.example                   # Client config template
│   ├── 📂 services/
│   │   ├── outlook_client.py          # COM & IMAP clients
│   │   └── tui.py                     # Rich telemetry UI terminal view
│   ├── 📂 database/
│   │   └── repository.py              # SQLite wrapper
│   ├── build_exe.bat                  # Compiles pyinstaller executable
│   └── run_agent.bat                  # Bootstrap batch script
│
├── 📂 central-server/                 # Central Server Components
│   ├── main.py                        # FastAPI startup orchestrator
│   ├── worker.py                      # RabbitMQ task consumer & PG registry writer
│   ├── requirements.txt               # Core requirements
│   ├── docker-compose.yml             # Docker stack definition
│   ├── Dockerfile                     # API container build instructions
│   ├── .env.example                   # Central server config template
│   ├── rabbitmq_python_package-*.whl  # Custom RabbitMQ library for downstream publishing
│   ├── 📂 app/
│   │   ├── config.py                  # Configurations loader
│   │   └── routes.py                  # REST API routes
│   └── 📂 services/
│       ├── db_service.py              # PostgreSQL database CRUD & schema
│       ├── storage_service.py         # NAS WebDAV uploads
│       └── rabbitmq_publisher.py      # Publishes to ingestion queue
│
└── 📂 dist 3/                          # Built packages & local downstream tools
    ├── rabbitmq_python_package-*.whl  # Service Queue Python wheel
    └── ragnarok_database_DEVELOPER_APIS.md # Developer API registry documentation
```

---

## Tech Stack

| Layer | Component | Tech Stack |
|---|---|---|
| **Client / Agent** | **Language & Framework** | Python 3.10+ |
| | **Mail Protocol** | `pywin32` (Outlook COM Interface) or `imaplib` (IMAP Client fallback) |
| | **Local Database** | SQLite (WAL mode, index-optimized) |
| | **Interface** | CLI with curses-based console telemetry TUI (`windows-curses` on Windows) |
| **Central Server** | **Language & Server** | Python 3.10+, FastAPI, Uvicorn, Nginx |
| | **Message Queue** | RabbitMQ (AMQP Protocol, `pika` library, custom `service_queue` client) |
| | **Primary Database** | PostgreSQL (BYTEA blocks for binary attachment blobs) |
| | **Secondary Backup** | WebDAV over HTTP (connected to remote office NAS) |
| | **Containerization** | Docker, Docker Compose |

---

## How to Clone and Run

### Step 1: Clone the Repository

Clone the codebase and step into the folder:
```bash
git clone https://github.com/dkoustubh/Ragnorok-Email-Service.git
cd Ragnorok-Email-Service
```

---

### Step 2: Setup and Deploy Central Server (Docker Compose)

The central server is designed to be fully containerized. It runs FastAPI, RabbitMQ, PostgreSQL, and Nginx.

#### 2a. Configure Environment Variables
Copy the server template config and update it:
```bash
cd central-server
cp .env.example .env
```
Ensure you provide the correct connection settings:
```ini
# Database (PostgreSQL inside Docker)
DB_HOST=192.168.11.86
DB_PORT=5432
DB_USER=admin
DB_PASSWORD=Ats@123*
DB_NAME=email_service

# NAS WebDAV configuration
NAS_URL=http://192.168.11.153:3000
NAS_USER=AI-GPU
NAS_PASSWORD=Atsit123*
NAS_FOLDER=Ragnarok_Email
STORAGE_MODE=nas

# RabbitMQ
RABBITMQ_HOST=rabbitmq
RABBITMQ_PORT=5672
RABBITMQ_USER=ragnarok
RABBITMQ_PASSWORD=1234
RABBITMQ_QUEUE=email_queue
```

#### 2b. Install custom RabbitMQ package wheel in the server venv (For local runs / testing)
If you want to run the FastAPI app or worker directly without containers for development, build a local virtual environment:
```bash
python -m venv venv
source venv/bin/activate  # macOS / Linux
# venv\Scripts\activate   # Windows

# Install wheel library and general requirements
pip install rabbitmq_python_package-0.1.0-py3-none-any.whl
pip install -r requirements.txt
```

#### 2c. Deploy Central Server stack using Docker Compose
Deploy everything into Docker in daemon mode:
```bash
docker-compose up --build -d
```
Scale backend FastAPI workers for round-robin load-balancing through Nginx:
```bash
docker-compose up --scale web=3 -d
```

To view running containers and logs:
```bash
docker-compose ps
docker-compose logs -f
```

---

### Step 3: Setup and Run Client Agent (E_Service)

The client agent scans mailboxes, runs keywords + fuzzy logic, and reports to the Central Server. It works in two ways:
1. **Outlook Mode (Windows only)**: Inspects the Outlook desktop client directly.
2. **IMAP Mode (Cross-platform)**: Connects to Office 365 / Gmail over secure IMAP.

#### 🚀 Windows One-Click Bootstrap (Recommended)
Simply navigate to the `E_Service` (or `sales-agent`) folder and double-click **`run_agent.bat`**.
This script will automatically:
1. Verify if Python is installed. If Python is missing, it **downloads and installs Python silently**.
2. Creates `.env` configuration file from the template.
3. Sets up a local virtual environment (`venv`) and upgrades `pip`.
4. Installs the exact libraries in `requirements.txt`.
5. Launches the interactive telemetry screen.

#### macOS & Linux Manual Setup (IMAP Mode)
1. Step into the agent directory:
   ```bash
   cd sales-agent # or E_Service
   ```
2. Create and activate a Python virtual environment:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```
3. Install the dependencies:
   ```bash
   pip install -r requirements.txt
   ```
4. Configure the `.env` settings:
   ```bash
   cp .env.example .env
   ```
   Modify `.env`:
   ```ini
   MONITORED_EMAIL=koustubh.deodhar@ats-group.com
   MAIL_CLIENT_MODE=imap
   IMAP_HOST=outlook.office365.com
   IMAP_PORT=993
   IMAP_PASSWORD=your_office_365_app_password_here
   
   API_INGEST_URL=http://192.168.11.86/api/v1/emails/submit
   DELIVERY_METHOD=api
   ```
5. Run the daemon:
   ```bash
   python main.py
   ```

#### 📊 TUI Shortcut Keys
When running, the terminal loads a telemetry console:
- **`Ctrl + Z`**: Open/close logs stream view.
- **`Ctrl + P`**: Pause/Resume the polling loop.
- **`Ctrl + R`**: Force an immediate inbox scan.
- **`Ctrl + S`**: Stop the polling process.
- **`Ctrl + Q`**: Exit/Quit.

---

## Developer API Reference

For developers looking to interface with the email and document registry, check out:
- **Interactive Swagger Docs**: `http://192.168.11.86/docs`
- **ReDoc API Portal**: `http://192.168.11.86/redoc`

Detailed documentation of endpoints (like creating nested document registries, fetching domain prompts, and markdown invalidation) is saved in [ragnarok_database_DEVELOPER_APIS.md](file:///Users/admin/Desktop/Ragnarok%20Email%20Service/dist%203/ragnarok_database_DEVELOPER_APIS.md).

### Quick Ingestion Check
```bash
# Verify system liveness
curl http://192.168.11.86/healthz

# Fetch central statistics
curl http://192.168.11.86/api/v1/stats
```

---

## Database Schema & Storage Format

### 🐘 PostgreSQL Relational Tables
Emails are stored securely in normalized tables:
- **`clients`**: Registry of clients matching specific email domains.
- **`users`**: Registry of sales reps sending emails.
- **`emails_registry`**: Stores email bodies, timestamps, and NAS backup path mappings.
- **`documents_registry`**: Stores document type, file name, validity status (`is_valid`), and the raw binary document payload (`BYTEA`).
- **`markdowns_registry`**: Stores generated markdown content summaries of documents.
- **`analyses_registry`**: Stores prompt analyses, gap analysis summaries, and comparisons.
- **`domains_registry`**: Stores prompts assigned to domains (e.g. Legal, Technical).

### 💾 Remote NAS Storage Hierarchy
When processing attachments, the worker backups a physical copy to the remote NAS under:
```
Ragnarok_Email/
└── 📂 [Company]/
    └── 📂 [Sender Name]/
        └── 📂 [Timestamp_Subject]/
            ├── 📄 body.txt
            ├── 📄 metadata.json
            └── 📂 Attachments/
                ├── spec_drawing.dwg
                └── quotation_doc.pdf
```

---

<p align="center">
  <b>Built with ⚡ by the Ragnarok Development Team</b>
</p>