> **Live app: [structify-teal.vercel.app](https://structify-teal.vercel.app/)** · [Deployment guide](DEPLOYMENT.md)

<h1 align="center">
  <br>
  <img src="https://img.shields.io/badge/Structify-AI%20Document%20Extraction-6366f1?style=for-the-badge&logo=files&logoColor=white" alt="Structify" />
  <br><br>
  Structify 2.0 — AI Document Extraction
</h1>

<p align="center">
  Extract structured data from PDFs, explore receipt spending, and ask questions with page citations.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/FastAPI-0.137-009688?style=flat-square&logo=fastapi&logoColor=white" />
  <img src="https://img.shields.io/badge/React-19-61DAFB?style=flat-square&logo=react&logoColor=black" />
  <img src="https://img.shields.io/badge/Gemini-2.5%20Flash-4285F4?style=flat-square&logo=google&logoColor=white" />
  <img src="https://img.shields.io/badge/PostgreSQL-Neon-336791?style=flat-square&logo=postgresql&logoColor=white" />
  <img src="https://img.shields.io/badge/Vite-8-646CFF?style=flat-square&logo=vite&logoColor=white" />
  <img src="https://img.shields.io/badge/License-MIT-green?style=flat-square" />
</p>

---

## 📖 Overview

**Structify 2.0** turns digital, scanned and mixed PDFs into structured JSON. It reads native text with **pdfplumber** and uses **Tesseract OCR** on scanned pages and relevant image regions. **Google Gemini** structures the extracted text.

The React workspace supports single and batch uploads, receipt analytics and document questions. PostgreSQL retains original PDFs privately alongside job records, page text and extraction results. The UI exposes extracted source pages and downloadable JSON.

---

## 🎬 Demo

Try the [live Vercel app](https://structify-teal.vercel.app/). The [archived demo video](https://drive.google.com/file/d/1WOl_qTwRvNO56OQ-oB2RlwviAZGAi7_S/view?usp=sharing) shows the earlier interface.

### Live Demo Limitations

The hosted version of Structify uses Vercel for the frontend and Render for the backend.

Semantic search and document-based AI question answering require a locally running Ollama instance with the `nomic-embed-text` embedding model. These features are currently unavailable in the hosted version.

To use the full application, including RAG-based document retrieval and page-cited answers, run Structify locally by following the [setup instructions](#getting-started).

---

##  Features

### Backend

- **PDF processing** — upload one PDF or select up to 100 per batch, up to 20 MiB each. Identical bytes reuse the existing document and job. Individual failed files can be retried.
- **Persistent jobs** — PostgreSQL tracks queued, processing, waiting for quota, completed and failed jobs. Workers reclaim interrupted extraction jobs after their lease expires.
- **Receipt validation** — purchase receipts receive a separate `eligible` or `needs_review` status. Other document types retain generic JSON extraction.
- **Spending analytics** — SQL aggregates eligible amounts by currency, month and merchant. Receipt counts also include records needing review.
- **Semantic retrieval** — a separate worker indexes page-aware chunks with Ollama embeddings and pgvector. Completed documents can be re-indexed from saved pages, retained PDFs or reliable legacy page markers.
- **Ask Structify** — Gemini routes a question to SQL analytics or document search. Financial answers link to matching receipts. Document answers quote retrieved text and cite its filename and page.

### Frontend

- **Workspace** — light mode by default, optional dark mode, collapsible navigation and a mobile drawer.
- **Upload and batches** — drag-and-drop single uploads, upload progress, per-file batch statuses and retry actions.
- **Overview and history** — document counts, recent activity and a searchable, filterable history table.
- **Document details** — validation issues, extracted source text and a collapsible JSON viewer with copy and download actions.
- **Spending and chat** — date, currency and merchant filters, spending drill-downs, suggested questions and clickable citations.

---

## Screenshots

### Workspace overview

The overview brings document status, upload actions and recent receipts together.

![Structify in light mode with document counts, upload actions and recent documents](docs/screenshots/overview-light.png)

<details>
<summary>Workspace overview in dark mode</summary>

![The same workspace overview with the dark theme enabled](docs/screenshots/overview-dark.png)

</details>

<details>
<summary>Bulk upload · Processing a 100-file batch</summary>

The progress bar tracks the whole batch. Each file has its own processing status, and completed receipts also show their validation result.

![Batch of 100 selected files with 12 completed, one processing and 87 queued](docs/screenshots/batch-progress.png)

</details>

<details>
<summary>Spending analytics · Monthly totals and top merchants</summary>

The dashboard counts eligible receipts and receipts needing review. Financial totals use eligible receipts and are grouped by currency.

![Spending dashboard with date and merchant filters, receipt counts, monthly INR spending and top merchants](docs/screenshots/spending.png)

</details>

<details>
<summary>Receipt review · Missing currency</summary>

Opening **Needs review** lists the affected receipts. Here, five receipts have an amount but no known currency, so they are excluded from spending totals.

![Needs review table with five linked receipts marked Unknown currency](docs/screenshots/needs-review.png)

</details>

<details>
<summary>Ask Structify · “How much did I spend last month?”</summary>

Ask Structify resolves the question to a November date range and returns separate SQL totals for INR and USD, with links to matching receipts.

![Chat answer for November 2026 with separate INR and USD totals and ten recent matching receipts](docs/screenshots/ask-spending.png)

</details>

---

##  Architecture

```mermaid
flowchart LR
UI[React workspace] --> API[FastAPI]
    API -->|Single or batch upload| Q[(PostgreSQL jobs and PDFs)]
    Q --> W[Extraction worker]
    W --> T[Native text and page OCR] --> G[Gemini structuring]
    G --> V[Receipt validation and generic results] --> DB[(PostgreSQL)]
    DB --> I[Index jobs] --> E[Ollama embeddings] --> PV[(pgvector chunks)]
    API --> S[Spending analytics] --> DB
    API --> C[Ask Structify] --> S
    C --> R[Cosine search] --> PV
```

Extraction and indexing run in the embedded worker by default. Indexing failures can be retried independently of a completed receipt.

---

##  Database Schema

| Tables | Purpose |
|---|---|
| `documents`, `processing_jobs` | Document metadata, extracted results, original bytes and durable processing state |
| `batches`, `batch_documents` | Ordered file selections and their upload or processing status |
| `purchase_receipts` | One validated receipt per document with a decimal amount and currency |
| `document_pages`, `index_jobs`, `document_chunks` | Numbered source text, indexing status, chunks and embeddings |

---

##  API Endpoints

Base URL: `http://localhost:8000`

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Database readiness check: 200 when available, 503 otherwise |
| `POST` | `/upload` | Upload a PDF file for processing |
| `POST` | `/jobs/{document_id}/retry` | Requeue a failed job using its stored original |
| `GET` | `/results/{document_id}` | Poll extraction status and get structured data |
| `GET` | `/documents` | List all documents (newest first) |
| `GET` | `/pdf/{document_id}` | Returns 410. Originals remain private |
| `POST / GET` | `/batches` | Create a batch or list batches |
| `GET` | `/batches/{id}` | File statuses and progress |
| `POST` | `/batches/{id}/files/{position}` | Upload or retry a file selection |
| `GET` | `/analytics/spending`, `/analytics/options`, `/analytics/receipts` | Spending summary, filters and contributing receipts |
| `POST` | `/retrieval/search` | Find relevant chunks with scores and page references |
| `POST / GET` | `/retrieval/documents/{id}/index` | Queue indexing or read its status |
| `POST` | `/chat` | Ask a spending or document question |
| `GET` | `/documents/{id}/pages/{page_number}` | Read an extracted source page |

Interactive API docs available at `http://localhost:8000/docs` (Swagger UI).

---

##  Tech Stack

| Layer | Technology |
|---|---|
| **Backend Framework** | FastAPI + Uvicorn |
| **AI / LLM** | Google Gemini 2.5 Flash (`google-genai`) |
| **Digital PDF Parsing** | pdfplumber |
| **OCR Engine** | Tesseract + pytesseract |
| **PDF → Image** | pdf2image + Poppler |
| **Database** | PostgreSQL (Neon serverless) via SQLAlchemy + psycopg 3 |
| **Frontend** | React 19 + Vite 8 |
| **Routing** | React Router DOM v7 |
| **HTTP Client** | Axios |
| **Styling** | Vanilla CSS with CSS custom properties |
| **Semantic search** | Ollama (`nomic-embed-text`, 768 dimensions by default) + pgvector cosine similarity |

---

## Free-tier deployment

React/Vite → **Vercel Hobby**; FastAPI/Docker → **Render Free**;
PostgreSQL → **Neon Free**; OCR → **Tesseract + Poppler**; AI → **Gemini**.

PostgreSQL retains the original PDF bytes with each job. The container only needs temporary space for extraction.

| Service | Configuration |
|---|---|
| Render backend | `DATABASE_URL`, `GEMINI_API_KEY`, `CORS_ORIGINS` |
| Optional backend setting | `GEMINI_MODEL` (defaults to `gemini-2.5-flash`) |
| Vercel frontend | `VITE_API_BASE_URL` set to your public HTTPS backend URL |

For this frontend deployment, set Render's allowed origin to:

```dotenv
CORS_ORIGINS=https://structify-teal.vercel.app
```

The origin has no trailing slash. Add other allowed origins as a comma-separated list when needed. Set Vercel's project root to `frontend`, install command to `npm ci`, build command to `npm run build`, and output directory to `dist`. Redeploy the frontend after changing `VITE_API_BASE_URL`, because Vite embeds it at build time. `frontend/vercel.json` handles direct navigation to app routes.

If uploads report “Cannot reach the backend,” verify the configured backend URL, check its `/health` endpoint, and ensure `CORS_ORIGINS` includes the exact frontend origin. A working frontend alone does not confirm backend connectivity.

Use free plans without enabling paid billing. Render can independently request
account verification; see [DEPLOYMENT.md](DEPLOYMENT.md) for that limitation and
exact setup steps. Free instances may sleep and take longer on the first request.

##  Getting Started

### Prerequisites

Make sure the following are installed on your system:

- Python 3.12 (used by the Docker image)
- Node.js 24.x
- [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) (Windows installer)
- [Poppler for Windows](https://github.com/oschwartz10612/poppler-windows/releases)
- A [Google Gemini API key](https://aistudio.google.com/app/apikey)
- A [Neon PostgreSQL](https://neon.tech) database (or any PostgreSQL instance)

---

### 1. Clone the Repository

```bash
git clone https://github.com/MikelBuilds/Structify-.git Structify
cd Structify
```

---

### 2. Backend Setup

```bash
cd backend
python -m venv venv

# Windows
# PowerShell: .\venv\Scripts\Activate.ps1
# Command Prompt: venv\Scripts\activate.bat

# macOS / Linux: source venv/bin/activate

python -m pip install -r requirements.txt
```

Copy `backend/.env.example` to `backend/.env` and fill in `DATABASE_URL`,
`GEMINI_API_KEY` and `CORS_ORIGINS`. See
[DEPLOYMENT.md](DEPLOYMENT.md) for exact Neon and deployment setup. For native
Windows OCR only, set `TESSERACT_PATH` and `POPPLER_PATH` if not on PATH; leave
both unset in Docker. Never put backend credentials in frontend variables.

For document search and cited chat answers, install pgvector on the PostgreSQL server. Startup enables the `vector` extension in the public schema if permitted. Install Ollama, run `ollama pull nomic-embed-text`, and keep Ollama running. The default embedding URL is `http://127.0.0.1:11434`. Set `EMBEDDING_BASE_URL` to a service reachable by both API and worker when deploying.

Start the backend (includes the worker by default):

```bash
python -m uvicorn main:app --reload --port 8000
```

The API will be live at `http://localhost:8000`
For a separate worker, set `STRUCTIFY_EMBEDDED_WORKER=false` on the API and run `python -m app.jobs` from `backend` in a second terminal with the same environment.

Interactive docs at `http://localhost:8000/docs`

---

### 3. Frontend Setup

Open another terminal at the repository root:

```bash
cd frontend
npm ci
npm run dev
```

The app will be live at `http://localhost:5173`. For local development, leave `VITE_API_BASE_URL` unset: Vite proxies `/api` to `http://127.0.0.1:8000`. If a local `frontend/.env` already points to production, remove that override to use the local backend. Use `CORS_ORIGINS=http://localhost:5173` for local backend configuration.

---

##  Project Structure

```
structify/
├── backend/
│   ├── main.py                   # FastAPI entry point + router registration
│   ├── requirements.txt
│   ├── Dockerfile                # Python + Tesseract + Poppler, one worker
│   ├── .env.example              # Backend configuration template
│   ├── tests/test_deployment.py  # Backend regression checks
│   └── app/
│       ├── jobs.py               # Extraction and indexing workers
│       ├── config.py             # Settings class
│       ├── database/
│       │   ├── connection.py     # SQLAlchemy engine + session
│       │   ├── models.py         # Documents, jobs, receipts and pages
│       │   └── schema.py         # Additive schema updates
│       ├── crud/
│       │   └── document_crud.py  # DB operations
│       └── services/
│           ├── extraction_service.py  # Page-aware extraction and OCR
│           ├── pdf_service.py         # pdfplumber digital extraction
│           ├── ocr_service.py         # Tesseract OCR for scanned PDFs
│           ├── retrieval.py           # Chunking, indexing and search
│           ├── analytics.py           # SQL spending queries
│           └── gemini_service.py      # Gemini prompt + JSON parsing
│
└── frontend/
    ├── index.html
    ├── vercel.json               # SPA route rewrites
    ├── .env.example              # API URL template
    ├── tests/deployment.test.js  # API configuration + polling checks
    ├── vite.config.js
    ├── package.json
    └── src/
        ├── App.jsx               # Root layout + routing
        ├── api/documentApi.js    # Axios instance + API functions
        ├── hooks/
        │   ├── useUpload.js      # Upload + polling state machine
        │   └── useDocuments.js   # Fetch list + fetch single doc
        ├── pages/
        │   ├── Dashboard.jsx     # Stats + recent documents
        │   ├── Upload.jsx / Batches.jsx   # Single and bulk uploads
        │   ├── Spending.jsx / Chat.jsx    # Analytics and Ask Structify
        │   ├── DocumentDetail.jsx # Metadata + saved JSON view
        │   └── History.jsx       # Full history with search & filter
        ├── components/
        │   ├── upload/UploadCard.jsx   # Drag-drop zone + progress stages
        │   ├── JSONViewer.jsx          # Recursive collapsible JSON tree
        │   └── documents/             # DocumentCard + DocumentList
        ├── styles/               # CSS tokens, global, components, animations
        └── utils/
            ├── formatters.js    # Key, value, and currency formatting
            └── resultPolling.js # Sequential, cancellable polling
```

---

##  How the AI Pipeline Works

1. **Upload** — the API saves the original and queues the job in one transaction. Identical bytes reuse the same job.
2. **Text extraction** — combine native text and OCR in reading order and retain one-based page numbers.
3. **Structuring and validation** — Gemini returns structured data. The worker validates purchase receipts, commits the result and job completion together, and removes temporary working files.
4. **Indexing** — split longer pages at paragraph, line or word boundaries (default 1,200 characters with up to 150 characters of overlap). Short pages stay together. Unchanged chunks reuse their embeddings.
5. **Answers** — SQL calculates exact spending totals per currency. Document search ranks chunks by cosine similarity and Ask Structify verifies that each displayed quotation occurs in its cited chunk.

---

## Development Checks

From `backend` with dependencies installed:

```bash
python -B -m unittest discover -s tests -v
```

From `frontend`:

```bash
node --test tests/*.test.js
npm run lint
npm run build
```

**Recorded checks:** 28 backend tests passed in the offline chat run, with 11 opt-in tests skipped. Two selected PostgreSQL integration checks passed separately, covering the 99-receipt analytics fixture (94 eligible, 5 needing review) and page citations with live Ollama and mocked Gemini. After the UI redesign, all 10 frontend tests, lint and the production build passed. Edge layout checks covered nine routes at desktop, tablet and mobile widths using synthetic API responses.

To reproduce integration checks, set `STRUCTIFY_QUEUE_TEST_POSTGRES=1` and point `STRUCTIFY_TEST_DATABASE_URL` at a test database that permits schema creation. Run the backend suite above. Set `STRUCTIFY_LIVE_OLLAMA=1` to include the live retrieval evaluation.

### Known limitations

- The shared workspace has no authentication or per-user document isolation. Use non-sensitive demo files.
- Gemini quotas can delay extraction. OCR and model output can require review. The recorded chat tests mocked Gemini routing and passage selection.
- Chat handles one spending or document lookup per question. Exact vector search scans matching chunks, and older documents need a retained source or reliable page boundaries for backfill.

##  Potential Improvements

- [x] Docker backend with Tesseract + Poppler
- [x] `.env.example` template file
- [ ] Alembic database migrations
- [ ] Authentication & per-user document isolation
- [ ] WebSocket push instead of polling
- [ ] Export to CSV / Excel in addition to JSON
- [ ] Configurable AI prompt / custom schema extraction

---

