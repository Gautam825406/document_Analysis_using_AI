# Documentation — PDF Document Analysis using LLM

Complete technical documentation for this project: what it does, how the pipeline works
end-to-end, every module and API endpoint, configuration, and troubleshooting.

For production deployment (Docker, reverse proxy, CI/CD, scaling), see
[DEPLOYMENT.md](DEPLOYMENT.md). This document covers the application itself.

---

## Table of Contents

1. [Overview](#1-overview)
2. [Architecture](#2-architecture)
3. [Project Structure](#3-project-structure)
4. [Setup & Installation](#4-setup--installation)
5. [Configuration](#5-configuration)
6. [Running the App](#6-running-the-app)
7. [Processing Pipeline (How It Works)](#7-processing-pipeline-how-it-works)
8. [Backend Module Reference](#8-backend-module-reference)
9. [API Reference](#9-api-reference)
10. [Troubleshooting](#10-troubleshooting)
11. [Frontend (Streamlit UI)](#11-frontend-streamlit-ui)
12. [Known Limitations](#12-known-limitations)
13. [Extending the Project](#13-extending-the-project)

---

## 1. Overview

This project lets a user upload a PDF and, backed by an LLM, get:

- **Summary** — a structured summary of the whole document.
- **Q&A (RAG)** — ask free-form questions; answers are grounded in retrieved passages of
  the document, with page-number citations.
- **Keywords** — the most important keywords/key phrases.
- **FAQs** — auto-generated frequently-asked-questions with answers.
- **Named Entities** — people, organizations, locations, dates, and misc entities.

**Pipeline at a glance:**

```
Streamlit UI  →  FastAPI backend  →  PyMuPDF text extraction  →  text cleaning
             →  sentence-aware chunking  →  Sentence-Transformers embeddings
             →  FAISS vector index  →  retriever  →  Groq LLM
             →  Summary / Q&A / Keywords / FAQs / Entities
```

Text extraction and chunking happen once per upload; embeddings and the FAISS index are
built once and reused for every Q&A query and every LLM feature call, all scoped to that
document's session.

---

## 2. Architecture

Two independent processes, talking over HTTP:

| Component | Technology | Port | Role |
|---|---|---|---|
| **Frontend** | Streamlit (`frontend/app.py`) | 8501 | UI: upload PDF, trigger analysis, render results |
| **Backend** | FastAPI (`backend/main.py` + `backend/routes.py`) | 8000 | PDF processing, embeddings, retrieval, LLM calls |

The frontend is a thin HTTP client — it holds no business logic beyond calling the
backend's `/api/*` endpoints and rendering JSON responses. All processing (PDF parsing,
chunking, embedding, retrieval, prompting the LLM) lives in the backend.

**State**: the backend keeps one in-memory dict (`backend/store.py: DOCUMENT_STORE`)
mapping `doc_id → DocumentSession` (cleaned text, page list, chunks, chunk-to-page map,
embeddings array, and the FAISS index object). There is no database and nothing is
persisted to disk — restarting the backend process clears every uploaded document. See
[Known Limitations](#12-known-limitations) for the implications.

**External dependency**: all LLM calls (summary, Q&A, keywords, FAQs, entities) go to the
**Groq API** (`backend/groq_client.py`) using the model set by `GROQ_MODEL` (default
`llama-3.1-8b-instant`). Embeddings are computed **locally** via `sentence-transformers`
(no external API call, no cost, but CPU/RAM cost on the backend host).

---

## 3. Project Structure

```
Document_analysis_using_llm/
├── backend/
│   ├── main.py          # FastAPI app: CORS, router mount, global exception handler
│   ├── routes.py        # All /api/* endpoint handlers
│   ├── config.py        # Settings loaded from .env (Settings dataclass)
│   ├── schemas.py        # Pydantic request/response models
│   ├── pdf_utils.py      # PDF → text extraction + cleaning (PyMuPDF)
│   ├── chunking.py       # Sentence-aware chunking + page attribution
│   ├── embeddings.py     # Sentence-Transformers embedding model wrapper
│   ├── vector_store.py   # FAISS index build/search (cosine similarity via inner product)
│   ├── retriever.py      # Top-k retrieval for Q&A + full-document context builder
│   ├── groq_client.py    # Groq chat completion calls + prompts for each feature
│   └── store.py          # In-memory DocumentSession store, keyed by doc_id
├── frontend/
│   └── app.py            # Streamlit UI (upload sidebar + 5 result tabs)
├── requirements.txt       # Pinned dependencies for both backend and frontend
├── .env.example           # Template for required environment variables
├── .env                   # Local secrets/config (not committed)
├── README.md              # Quick-start instructions
├── DEPLOYMENT.md           # Production deployment guide (Docker, VPS, CI/CD, scaling)
└── DOCUMENTATION.md        # This file
```

---

## 4. Setup & Installation

### Prerequisites

- Python 3.12 (the pinned dependencies, especially `pymupdf`/`faiss-cpu`/
  `sentence-transformers`, are validated against this version).
- A [Groq API key](https://console.groq.com) (free tier is sufficient to run this app).
- ~2GB free disk/RAM headroom — `sentence-transformers` pulls in `torch`, which is the
  heaviest dependency.

### Steps

```powershell
# 1. Create and activate a virtual environment
python -m venv venv
venv\Scripts\Activate.ps1        # Windows PowerShell
# source venv/bin/activate       # macOS/Linux

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment variables
copy .env.example .env
# then edit .env and set GROQ_API_KEY
```

The first time the backend runs, `sentence-transformers` downloads the
`all-MiniLM-L6-v2` model weights (~90MB) to its local cache — this requires internet
access on first run only.

---

## 5. Configuration

All configuration is environment-variable driven, loaded via `python-dotenv` in
`backend/config.py` (backend) and `frontend/app.py` (frontend). See `.env.example`:

| Variable | Default | Used by | Purpose |
|---|---|---|---|
| `GROQ_API_KEY` | *(required, no default)* | backend | Groq API authentication. Without it, every LLM-backed endpoint returns a 502. |
| `GROQ_MODEL` | `llama-3.1-8b-instant` | backend | Groq chat model used for all generation calls. |
| `EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | backend | Sentence-Transformers model name for local embeddings. |
| `CHUNK_SIZE` | `1000` | backend | Target character length per chunk (soft limit; see [chunking](#chunkingpy)). |
| `CHUNK_OVERLAP` | `150` | backend | Characters of trailing context carried into the next chunk. |
| `MAX_CONTEXT_CHARS` | `20000` | backend | Cap on document text sent to the LLM for whole-document features (summary/keywords/FAQs/entities); longer documents are downsampled (see [retriever.py](#retrieverpy)). |
| `MAX_UPLOAD_MB` | `20` | backend | Max accepted PDF upload size. |
| `DEFAULT_TOP_K` | `5` | backend (unused directly; frontend/request default) | Default number of chunks retrieved per Q&A query. |
| `BACKEND_URL` | `http://localhost:8000` | frontend | Base URL the Streamlit app calls for all `/api/*` requests. |

Change these in `.env` and restart the backend (`--reload` picks up code changes, but env
vars are read once at process start, so a `.env` edit needs a process restart).

---

## 6. Running the App

From the project root, with the virtual environment activated:

```powershell
# Terminal 1 — backend
uvicorn backend.main:app --reload --port 8000

# Terminal 2 — frontend
streamlit run frontend/app.py
```

- UI: http://localhost:8501
- Interactive API docs (Swagger): http://localhost:8000/docs
- Health check: http://localhost:8000/api/health

Workflow in the UI: upload a PDF in the sidebar → click **Process Document** → once
processed, use the **Summary / Q&A / Keywords / FAQs / Entities** tabs.

---

## 7. Processing Pipeline (How It Works)

### Step 1 — Upload & validate (`routes.py: upload`)
- Rejects non-`.pdf` filenames and files over `MAX_UPLOAD_MB`.
- Reads the raw bytes; nothing is written to disk.

### Step 2 — Text extraction (`pdf_utils.py: extract_pages`)
- Opens the PDF in-memory with **PyMuPDF (`fitz`)** and extracts plain text per page
  (`page.get_text("text")`).
- If the PDF can't be opened, raises a `400`. If the extracted text is shorter than
  `MIN_EXTRACTABLE_CHARS` (30 chars) across the whole document, it's treated as a
  scanned/image-only PDF and rejected with a `422` — **OCR is explicitly out of scope**.

### Step 3 — Cleaning (`pdf_utils.py: clean_page_text`, `detect_repeated_lines`)
- Unicode-normalizes text (NFKC).
- Strips standalone page-number lines (`Page 3`, `3 of 10`, `- 3 -`) via regex.
- Collapses repeated whitespace/blank lines.
- Detects lines repeated across ≥60% of pages (headers/footers/watermarks) and strips
  them from every page.

### Step 4 — Chunking (`chunking.py: build_chunks_with_pages`)
- Splits cleaned text into sentences with a regex-based splitter (`_SENT_SPLIT_RE`) —
  looks for `.`/`!`/`?` followed by whitespace and a capital letter/digit/quote, which
  avoids most abbreviation false-splits without a full NLP sentence tokenizer.
- Greedily packs sentences into chunks up to `CHUNK_SIZE` characters, carrying up to
  `CHUNK_OVERLAP` characters of trailing sentences into the next chunk for retrieval
  continuity across chunk boundaries.
- **Hard-split fallback**: if any pass produces a chunk >1.5× `CHUNK_SIZE` (e.g., one
  giant run-on "sentence" with no punctuation), all chunks are hard-split by raw
  character count instead — a safety net so no chunk is ever wildly oversized.
- Each chunk is mapped back to a page number by locating its first 50 characters in the
  full concatenated text and binary-searching (`bisect`) the page offset table.

### Step 5 — Embeddings (`embeddings.py: embed_texts`)
- Encodes every chunk with `sentence-transformers` (`all-MiniLM-L6-v2` by default),
  L2-normalized, batch size 32. The model is loaded once per process and cached
  (`functools.lru_cache`).
- Normalized embeddings mean **cosine similarity = inner product**, which is what the
  FAISS index below relies on.

### Step 6 — Vector index (`vector_store.py: build_index`)
- Builds a `faiss.IndexFlatIP` (flat, exact inner-product search — no approximation,
  appropriate given per-document chunk counts are small, typically tens to low
  hundreds).
- The index, embeddings, chunks, and page map are all stored together in the
  `DocumentSession` for that `doc_id`.

### Step 7a — Q&A retrieval (`retriever.py: retrieve_top_k`)
- Embeds the user's question with the same model, searches the FAISS index for the
  `top_k` nearest chunks (default 5, capped by `DEFAULT_TOP_K`/request param), and
  returns each match's chunk id, text, source page, and similarity score.

### Step 7b — Whole-document context (`retriever.py: get_document_context`)
- Used by Summary/Keywords/FAQs/Entities, which need broad document coverage rather than
  query-specific retrieval.
- If the cleaned document text fits under `MAX_CONTEXT_CHARS`, it's sent whole.
- Otherwise, chunks are **evenly downsampled** across the document (via `np.linspace`
  over chunk indices) so the LLM sees representative content from the beginning, middle,
  and end rather than just the first `MAX_CONTEXT_CHARS` characters.

### Step 8 — LLM generation (`groq_client.py`)
- All calls go through a shared `_chat()` helper to the Groq Chat Completions API with
  per-feature system prompts:
  - **`generate_answer`** — strict "answer only from context, cite page numbers, say so
    if not found" instruction (grounded RAG, not open-domain).
  - **`generate_summary`** — free-text structured summary.
  - **`generate_keywords`** / **`generate_faqs`** / **`generate_entities`** — all use
    Groq's JSON mode (`response_format: json_object`) with an explicit schema described
    in the prompt, parsed via `_safe_json_parse` (falls back to regex-extracting the
    first `{...}` block if the model wraps JSON in prose).

---

## 8. Backend Module Reference

### `config.py`
Frozen `Settings` dataclass populated from environment variables at import time (see
[Configuration](#5-configuration) for the full variable table).

### `main.py`
FastAPI app entry point. Configures CORS (currently locked to
`http://localhost:8501` — update this for any other frontend origin, see
[DEPLOYMENT.md](DEPLOYMENT.md#8-security-hardening-checklist)), mounts `routes.router`,
and installs a catch-all exception handler that logs the full traceback server-side but
returns a generic `{"detail": "Internal server error"}` to the client (no stack traces
leaked to the frontend).

### `routes.py`
All endpoints, prefixed `/api`. See [API Reference](#9-api-reference) for full request/
response detail.

### `schemas.py`
Pydantic models for every request/response body. `KeywordsRequest.max_keywords` and
`FaqsRequest.num_faqs` are bounded (`ge`/`le`) so clients can't request absurd volumes.

### `pdf_utils.py`
PDF → cleaned text, described in [Step 2–3](#step-2--text-extraction-pdf_utilspy-extract_pages)
above.

### `chunking.py`
Sentence-aware chunking with page attribution, described in
[Step 4](#step-4--chunking-chunkingpy-build_chunks_with_pages) above.

### `embeddings.py`
Thin wrapper around `SentenceTransformer.encode`, with the model cached process-wide via
`functools.lru_cache(maxsize=1)` — the ~90MB model loads once, not per request.

### `vector_store.py`
FAISS `IndexFlatIP` build/search helpers — exact (non-approximate) cosine-similarity
search over normalized embeddings.

### `retriever.py`
Two retrieval modes: top-k semantic search for Q&A, and full/downsampled context for
whole-document features. See [Step 7a/7b](#step-7a--qa-retrieval-retrieverpy-retrieve_top_k)
above.

### `groq_client.py`
All Groq API interaction: a shared `_chat()` call wrapper, `GroqAPIError` (raised on any
Groq SDK exception or missing API key), `_safe_json_parse` for robust JSON-mode parsing,
and one prompt-building function per feature (`generate_answer`, `generate_summary`,
`generate_keywords`, `generate_faqs`, `generate_entities`).

### `store.py`
`DocumentSession` dataclass + `DOCUMENT_STORE: Dict[str, DocumentSession]` — the entire
persistence layer. `get_document(doc_id)` raises `404` if the id is unknown (e.g., after a
backend restart), which the frontend surfaces as "Session expired... please re-upload."

---

## 9. API Reference

Base URL: `http://localhost:8000` (or `BACKEND_URL`). All endpoints are under `/api`.
Interactive docs with live request testing: `/docs` (Swagger UI) or `/redoc`.

### `GET /api/health`
Liveness/readiness check.

**Response 200**
```json
{ "status": "ok", "groq_key_configured": true }
```
`groq_key_configured: false` means `GROQ_API_KEY` is unset — upload will still work, but
every LLM-backed endpoint will fail with a 502.

---

### `POST /api/upload`
Upload and process a PDF: extract, clean, chunk, embed, and index it. Must be called
before any other document-scoped endpoint.

**Request**: `multipart/form-data`, field `file` — a `.pdf` file.

**Response 200**
```json
{
  "doc_id": "3f9e1c2b7a4d4e6f8a9b0c1d2e3f4a5b",
  "filename": "report.pdf",
  "num_pages": 12,
  "num_chunks": 34,
  "char_count": 28451
}
```

**Errors**
| Status | Cause |
|---|---|
| 400 | Filename doesn't end in `.pdf`, file exceeds `MAX_UPLOAD_MB`, or PyMuPDF can't open it |
| 422 | PDF opened but yielded less than 30 extractable characters (likely scanned/image-only) |
| 500 | Chunking/embedding/indexing failed unexpectedly |

---

### `POST /api/ask`
Ask a question about an uploaded document (RAG).

**Request**
```json
{ "doc_id": "3f9e...", "question": "What is the termination notice period?", "top_k": 5 }
```
`top_k` is optional (default 5).

**Response 200**
```json
{
  "answer": "The termination notice period is 30 days (Page 4).",
  "sources": [
    { "chunk_id": 12, "page": 4, "text": "...either party may terminate with 30 days...", "score": 0.83 }
  ]
}
```

**Errors**: `400` empty question · `404` unknown/expired `doc_id` · `502` Groq API error.

---

### `POST /api/summary`
**Request**: `{ "doc_id": "3f9e..." }`
**Response 200**: `{ "summary": "..." }`
**Errors**: `404` unknown `doc_id` · `502` Groq API error.

---

### `POST /api/keywords`
**Request**: `{ "doc_id": "3f9e...", "max_keywords": 15 }` (`max_keywords` optional, 1–50, default 15)
**Response 200**: `{ "keywords": ["termination clause", "confidentiality", ...] }`

---

### `POST /api/faqs`
**Request**: `{ "doc_id": "3f9e...", "num_faqs": 5 }` (`num_faqs` optional, 1–20, default 5)
**Response 200**
```json
{ "faqs": [ { "question": "What happens on breach?", "answer": "..." } ] }
```

---

### `POST /api/entities`
**Request**: `{ "doc_id": "3f9e..." }`
**Response 200**
```json
{ "entities": [ { "text": "Acme Corp", "type": "ORGANIZATION" }, { "text": "January 2026", "type": "DATE" } ] }
```
`type` is one of `PERSON`, `ORGANIZATION`, `LOCATION`, `DATE`, `MISC`.

---

All `/summary`, `/keywords`, `/faqs`, `/entities` endpoints share the same `404` (unknown
`doc_id`) and `502` (Groq API error) error behavior as `/ask`.

---

## 10. Troubleshooting

**`groq`/`httpx` `TypeError: Client.__init__() got an unexpected keyword argument 'proxies'`**
Older `groq` SDK versions instantiate their internal `httpx.Client` with a `proxies=`
kwarg that newer `httpx` releases removed. This project pins `httpx==0.27.2` in
`requirements.txt` specifically to avoid this — if you see this error, you likely have a
stale/unpinned environment. Fix: `pip install -r requirements.txt` in a clean virtualenv
(don't upgrade `httpx` independently).

**`GROQ_API_KEY is not configured`**
`.env` is missing, wasn't copied from `.env.example`, or the backend was started before
`.env` was created (env vars load once at process start — restart uvicorn after editing
`.env`). Confirm with `GET /api/health` → `groq_key_configured`.

**"Session expired or document not found" after re-uploading nothing**
The backend restarted (e.g., `--reload` picked up a code change, or the process crashed)
and its in-memory `DOCUMENT_STORE` was wiped. Re-upload the PDF — this is expected
behavior given the current architecture (see [Known Limitations](#12-known-limitations)).

**422 "Could not extract readable text from this PDF"**
The PDF has no extractable text layer — it's a scanned image or a PDF with text stored as
outlined/vector shapes. OCR is out of scope for this project; you'd need to run an OCR
step (e.g., `pytesseract`) upstream and feed extracted text in separately.

**Upload succeeds but Summary/Q&A/etc. all return 502**
Almost always a Groq API issue: invalid/expired key, rate limit exceeded, or a transient
Groq outage. Check the backend log (`backend_log.txt` if redirected, or the uvicorn
console) for the underlying exception message forwarded in the `detail` field.

**Streamlit shows "Cannot reach backend"**
The FastAPI backend isn't running, isn't on the port `BACKEND_URL` expects (default
`8000`), or CORS in `backend/main.py` doesn't allow the frontend's origin. Confirm the
backend responds: `curl http://localhost:8000/api/health`.

**First backend startup is slow / seems to hang**
Normal — `sentence-transformers` downloads and loads the embedding model (~90MB) on
first use. Subsequent starts are fast (weights are cached locally).

**Answers ignore obvious content / cite the wrong page**
Check `num_chunks` returned by `/api/upload` — if a document produced very few chunks
relative to its length, the sentence splitter may have merged too aggressively (unusual
punctuation/formatting). Try lowering `CHUNK_SIZE` in `.env` for denser retrieval
granularity.

---

## 11. Frontend (Streamlit UI)

`frontend/app.py` is a single-file Streamlit app:

- **Sidebar** — file uploader + "Process Document" button, calling `POST /api/upload`.
  On success, stores `doc_id`/`filename`/`num_pages`/`num_chunks` in `st.session_state`
  and clears any previous results (`reset_results()`).
- **Main area** — five tabs, each independently calling its corresponding endpoint and
  caching the result in `st.session_state` so switching tabs doesn't lose prior results:
  - **Summary** — "Generate Summary" button → renders returned markdown.
  - **Q&A** — free-text question box; keeps a running `chat_history` list (question,
    answer, sources) rendered newest-first, each with an expandable "Sources" section
    showing page number, similarity score, and the retrieved excerpt.
  - **Keywords** — comma-joined list.
  - **FAQs** — each FAQ rendered as an expander (question as header, answer inside).
  - **Entities** — grouped and rendered by entity type.
- **Error handling** — `api_post()` centralizes all backend calls: network errors show
  "Cannot reach backend"; a `404` clears `doc_id` and prompts re-upload (session expired);
  any other `4xx/5xx` surfaces the backend's `detail` message via `st.error`.

---

## 12. Known Limitations

- **In-memory-only session store** — no persistence, no multi-instance/horizontal
  scaling without a Redis (or similar) refactor. Every backend restart clears all
  uploaded documents. See [DEPLOYMENT.md §9](DEPLOYMENT.md#9-scaling-beyond-a-single-instance)
  for the required refactor path.
- **No OCR** — scanned/image-only PDFs are rejected outright; only PDFs with an
  extractable text layer are supported.
- **No authentication/authorization** — any client that can reach the backend can
  upload documents and query any `doc_id` it knows. Fine for an internal/demo tool, not
  suitable as-is for handling sensitive or multi-tenant documents in production without
  adding an auth layer.
- **Single LLM provider** — hardcoded to Groq; swapping providers means rewriting
  `groq_client.py`.
- **No rate limiting** — nothing in the app itself protects the Groq API quota from
  abuse; see [DEPLOYMENT.md §8](DEPLOYMENT.md#8-security-hardening-checklist) for adding
  it at the reverse-proxy layer.
- **English-oriented sentence splitting** — the regex-based sentence splitter
  (`chunking.py`) assumes Latin-script sentence punctuation and capitalization
  conventions; results on other languages/scripts may be less accurate.

---

## 13. Extending the Project

Common next steps, and where they'd land in the codebase:

- **Persist sessions** → replace `backend/store.py`'s dict with Redis; see
  [DEPLOYMENT.md §9](DEPLOYMENT.md#9-scaling-beyond-a-single-instance) for the exact plan.
- **Add OCR support** → add a fallback in `pdf_utils.py: process_pdf` that runs
  `pytesseract`/`pdf2image` when `extract_pages` yields near-empty text, before raising
  the 422.
- **Swap or add LLM providers** → introduce a provider-agnostic interface alongside
  `groq_client.py` (e.g., `llm_client.py` with a `generate_answer`/`generate_summary`/…
  contract), and select an implementation via a new `LLM_PROVIDER` env var.
- **Multi-document / cross-document Q&A** → `DocumentSession` and `retrieve_top_k` are
  already keyed by `doc_id`; a multi-doc feature would mean searching across several
  sessions' FAISS indices (or a single shared index with a per-chunk `doc_id` field) and
  merging results.
- **Authentication** → add a FastAPI dependency (e.g., API key header or JWT) on
  `routes.router` and scope `DOCUMENT_STORE` keys by user/tenant, not just `doc_id`.
