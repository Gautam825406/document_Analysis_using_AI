# Documind: Project Documentation

## 1. Project overview

Documind is a full-stack PDF analysis application. It lets a user upload a text-based PDF,
builds a searchable semantic index of the document, and exposes five analysis tools:

- A document summary
- Source-grounded question answering
- Keyword and key-phrase extraction
- FAQ generation
- Named-entity extraction

The browser interface is built with React and Vite. The API is built with FastAPI. PDF text
is extracted with PyMuPDF, split into overlapping chunks, embedded with a Sentence
Transformers model, and indexed in FAISS. Generative features use the OpenAI Responses API.

The application is designed as a local or single-process demonstration. Uploaded documents,
extracted text, embeddings, and vector indexes exist only in backend memory and disappear
when the backend process stops.

## 2. Main capabilities

### PDF upload and validation

The application accepts PDF files up to 20 MB by default. The frontend performs an initial
file-type and size check, and the backend independently validates the filename extension and
actual request size. The backend extracts text from every page and rejects documents from
which fewer than 30 readable characters can be obtained.

### Text cleanup

Extracted page text is Unicode-normalized and cleaned before analysis. The processing removes:

- Standalone page-number lines such as `12`, `Page 12`, or `12 of 20`
- Dashed page numbers such as `- 12 -`
- Repeated short lines found on at least 60% of pages, which commonly removes headers and
  footers
- Excess horizontal whitespace and excessive blank lines

### Semantic retrieval

Clean text is split into sentence-aware, overlapping chunks. Each chunk is transformed into a
normalized vector with the configured Sentence Transformers model. FAISS inner-product search
then ranks chunks against an embedded user question. Because the vectors are normalized,
inner product functions as cosine similarity.

### AI analysis

The backend uses the configured OpenAI model for all generative features:

- Question answering receives only the retrieved chunks and is instructed not to use outside
  knowledge.
- Summaries cover the main points and structure of the supplied document context.
- Keywords, FAQs, and entities request strict JSON outputs, which the backend parses into typed
  API responses.
- Named entities are classified as `PERSON`, `ORGANIZATION`, `LOCATION`, `DATE`, or `MISC`.

## 3. Technology stack

| Layer | Technology | Purpose |
|---|---|---|
| Frontend | React 18 | Component-based browser interface |
| Build tooling | Vite 8 | Development server and production bundling |
| Backend | FastAPI | HTTP API, validation, routing, and OpenAPI docs |
| Data models | Pydantic 2 | Request and response validation |
| PDF parsing | PyMuPDF (`fitz`) | Text extraction from PDF pages |
| Embeddings | Sentence Transformers | Local semantic-vector generation |
| Vector search | FAISS CPU | In-memory similarity index |
| LLM integration | OpenAI Python SDK | Calls to the Responses API |
| Numeric processing | NumPy | Embedding arrays and context sampling |
| Configuration | python-dotenv | Loading values from `.env` |
| API server | Uvicorn | ASGI development/production server |

## 4. Repository structure

```text
Document_analysis_using_llm/
├── backend/
│   ├── __init__.py
│   ├── chunking.py          # Sentence splitting and overlapping chunks
│   ├── config.py            # Environment-backed application settings
│   ├── embeddings.py        # Sentence Transformer loading and encoding
│   ├── main.py              # FastAPI application, CORS, error handler
│   ├── openai_client.py     # OpenAI calls and response parsing
│   ├── pdf_utils.py         # PDF extraction and text cleanup
│   ├── retriever.py         # Semantic retrieval and context selection
│   ├── routes.py            # API endpoints and workflow orchestration
│   ├── schemas.py           # Pydantic API models
│   ├── store.py             # In-memory document session store
│   └── vector_store.py      # FAISS index creation and search
├── frontend/
│   ├── src/
│   │   ├── api.js           # HTTP client helpers
│   │   ├── App.jsx          # Complete application UI and state
│   │   ├── main.jsx         # React entry point
│   │   └── styles.css       # Responsive application styles
│   ├── index.html
│   ├── package.json
│   ├── package-lock.json
│   └── vite.config.js       # React plugin, port, and API proxy
├── .env.example             # Backend configuration template
├── .gitignore
├── DEPLOYMENT.md
├── DOCUMENTATION.md
├── README.md
├── document.md              # This detailed project guide
└── requirements.txt
```

## 5. System architecture

```text
Browser
  │
  │ PDF upload / JSON requests
  ▼
React application
  │
  │ /api requests (Vite proxy in local development)
  ▼
FastAPI routes
  ├── PDF extraction and cleanup
  ├── Sentence-aware chunk creation
  ├── Sentence Transformer embeddings
  ├── In-memory FAISS index and document session
  └── OpenAI Responses API
        ├── Summary
        ├── Grounded answer
        ├── Keywords
        ├── FAQs
        └── Entities
```

The upload path performs document preparation once. Later analysis requests use the returned
`doc_id` to locate the prepared session. Question answering performs vector retrieval before
calling OpenAI. The other four analyses use a bounded, document-wide context selected by the
retriever module.

## 6. Processing workflow

### 6.1 Upload and indexing

1. The browser sends the PDF as `multipart/form-data` to `POST /api/upload`.
2. The backend verifies the `.pdf` filename and configured upload limit.
3. `pdf_utils.process_pdf` opens the bytes with PyMuPDF and extracts each page.
4. Page text is normalized and cleaned; repeated headers and footers are removed.
5. The API rejects image-only or effectively empty documents.
6. `build_chunks_with_pages` creates chunks and assigns an approximate source page to each.
7. `embed_texts` creates normalized `float32` embeddings.
8. `build_index` adds the embeddings to a `faiss.IndexFlatIP` index.
9. A random hexadecimal `doc_id` is generated.
10. The complete `DocumentSession` is saved in the process-wide `DOCUMENT_STORE`.
11. The API returns document metadata to the frontend.

The embedding model is loaded lazily and cached with `lru_cache`, so the first upload may be
slower while the model initializes. Subsequent uploads reuse the same model instance.

### 6.2 Question answering

1. The frontend sends `doc_id`, `question`, and optionally `top_k`.
2. The question is embedded with the same model used for document chunks.
3. FAISS returns the highest-scoring chunk indexes.
4. The backend attaches chunk text, its stored page number, and similarity score.
5. OpenAI receives only those retrieved excerpts plus the question.
6. The answer prompt requires page citations and requires the model to say when the excerpts do
   not contain the answer.
7. The response includes both the generated answer and the retrieved sources.

### 6.3 Document-wide analysis

Summary, keyword, FAQ, and entity endpoints call `get_document_context`. If the cleaned
document is within `MAX_CONTEXT_CHARS`, the entire text is used. If it is longer, the
application samples chunks at evenly spaced positions throughout the document and truncates
the combined result to the configured limit. This offers broad coverage but is not a
hierarchical or exhaustive long-document summarization strategy.

### 6.4 Structured OpenAI responses

Keyword, FAQ, and entity generation instruct the model to return a JSON object. The client
first attempts normal JSON decoding. If that fails, it searches the response for the first
object-like substring and tries again. Invalid output becomes an `OpenAIAPIError`, which the
route exposes as an HTTP 502 response.

OpenAI calls use:

- The model in `OPENAI_MODEL`
- Minimal reasoning effort
- A 60-second SDK timeout
- A feature-specific output-token limit
- One retry with twice the output-token allowance only when the first response is incomplete
  specifically because it reached `max_output_tokens`

## 7. Backend modules

### `backend/config.py`

Loads `.env` when the module is imported and creates one immutable `Settings` object. Numeric
environment values are converted to integers during startup, so invalid numeric values prevent
the application from importing successfully.

### `backend/main.py`

Creates the FastAPI app, adds the API router, allows local frontend origins
`http://localhost:5173` and `http://127.0.0.1:5173`, and installs a catch-all exception handler.
Unhandled errors are logged through Uvicorn and returned to clients as a generic
`500 Internal server error` response.

### `backend/routes.py`

Coordinates each user-facing workflow. It converts PDF-processing validation failures to 400
or 422 responses and converts OpenAI failures to 502 responses.

### `backend/store.py`

Defines `DocumentSession` and the global dictionary used as the document store. A session
contains:

- Document ID and original filename
- Full cleaned text and page text
- Chunks and their page mappings
- NumPy embeddings
- FAISS index
- Creation timestamp

The creation timestamp is recorded but is not currently used for expiration. There is no
endpoint for deleting a backend session; removing a document in the UI only clears browser
state.

### `backend/pdf_utils.py`

Extracts text, performs normalization, detects repeated lines, and creates the joined document
text. It does not perform OCR.

### `backend/chunking.py`

Splits on likely sentence boundaries and attempts to keep chunks near `CHUNK_SIZE` characters.
It carries complete trailing sentences up to `CHUNK_OVERLAP` characters into the next chunk.
Unusually long chunks are hard-split by character count. Page mapping is approximate: the
module locates the first 50 characters of each chunk in the full text and uses character
offsets to infer the page.

### `backend/embeddings.py`

Lazily loads the configured Sentence Transformer and encodes batches of up to 32 texts. Output
vectors are normalized and converted to `float32`, as required by FAISS.

### `backend/vector_store.py`

Creates an exact, non-approximate `IndexFlatIP` index and performs top-k inner-product search.
This is simple and accurate for a single document, but memory and query costs grow with the
number of chunks.

### `backend/retriever.py`

Runs question retrieval and selects bounded document context. Search results expose raw cosine
similarity values; no minimum relevance threshold is applied.

### `backend/openai_client.py`

Creates the OpenAI SDK client on first use, calls the Responses API, supplies task prompts, and
parses structured results. Upload and indexing can work without an OpenAI key, but all
generative analysis endpoints require one.

### `backend/schemas.py`

Defines the public request and response shapes. Pydantic constrains `max_keywords` to 1–50 and
`num_faqs` to 1–20. `top_k` currently has no explicit lower or upper validation constraint.

## 8. Frontend behavior

`App.jsx` contains the complete user workflow:

- Click-to-select and drag-and-drop PDF upload
- Client-side 20 MB limit
- Upload progress and friendly error messages
- Document name, page count, section count, and approximate character count
- Tabs for Summary, Ask AI, Keywords, FAQs, and Entities
- Cached analysis results within the current browser state
- Regeneration of summaries
- Expandable source excerpts for answers
- Collapsible FAQ entries
- Entity grouping by returned entity type
- Document replacement and removal

The UI does not automatically call analysis endpoints after upload. Each feature runs when the
user requests it, reducing unnecessary OpenAI usage.

`api.js` uses `VITE_API_URL` as an optional API origin. Without it, requests are relative to
the frontend origin. During local development, Vite proxies `/api` to
`http://127.0.0.1:8001`. API error details are displayed when possible; network failures use a
friendly server-unavailable message. If analysis returns 404, the UI clears the current
document because its backend session no longer exists.

## 9. API reference

All application endpoints use the `/api` prefix. FastAPI also exposes interactive documentation
at `/docs` and the OpenAPI schema at `/openapi.json`.

### Health check

`GET /api/health`

Response:

```json
{
  "status": "ok",
  "openai_key_configured": true
}
```

This confirms application availability and whether a non-placeholder API key was loaded. It
does not make a test request to OpenAI.

### Upload a PDF

`POST /api/upload`

Content type: `multipart/form-data`

| Field | Type | Required | Description |
|---|---|---|---|
| `file` | PDF file | Yes | Document to extract, chunk, embed, and index |

Response:

```json
{
  "doc_id": "a1b2c3...",
  "filename": "report.pdf",
  "num_pages": 12,
  "num_chunks": 38,
  "char_count": 28450
}
```

### Ask a question

`POST /api/ask`

Request:

```json
{
  "doc_id": "a1b2c3...",
  "question": "What is the main conclusion?",
  "top_k": 5
}
```

Response:

```json
{
  "answer": "The document concludes that ... (Page 8).",
  "sources": [
    {
      "chunk_id": 21,
      "page": 8,
      "text": "Relevant source excerpt...",
      "score": 0.72
    }
  ]
}
```

### Generate a summary

`POST /api/summary`

Request:

```json
{ "doc_id": "a1b2c3..." }
```

Response:

```json
{ "summary": "The document describes..." }
```

### Extract keywords

`POST /api/keywords`

Request:

```json
{
  "doc_id": "a1b2c3...",
  "max_keywords": 15
}
```

Response:

```json
{
  "keywords": ["retrieval-augmented generation", "vector search"]
}
```

### Generate FAQs

`POST /api/faqs`

Request:

```json
{
  "doc_id": "a1b2c3...",
  "num_faqs": 5
}
```

Response:

```json
{
  "faqs": [
    {
      "question": "What problem does the document address?",
      "answer": "It addresses..."
    }
  ]
}
```

### Extract entities

`POST /api/entities`

Request:

```json
{ "doc_id": "a1b2c3..." }
```

Response:

```json
{
  "entities": [
    {
      "text": "OpenAI",
      "type": "ORGANIZATION"
    }
  ]
}
```

### Common status codes

| Status | Meaning |
|---|---|
| `200` | Request completed successfully |
| `400` | Invalid file, oversized upload, unreadable PDF, or empty question |
| `404` | Unknown document ID or backend session was lost |
| `422` | Insufficient extractable text or Pydantic request-validation failure |
| `500` | Document processing or unexpected server failure |
| `502` | OpenAI request or response-processing failure |

## 10. Configuration

Create `.env` in the repository root using `.env.example` as a template:

```dotenv
OPENAI_API_KEY=your_openai_api_key_here
OPENAI_MODEL=gpt-5.6
EMBEDDING_MODEL=all-MiniLM-L6-v2
CHUNK_SIZE=1000
CHUNK_OVERLAP=150
MAX_CONTEXT_CHARS=20000
MAX_UPLOAD_MB=20
DEFAULT_TOP_K=5
```

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | Empty | Required for summaries, Q&A, keywords, FAQs, and entities |
| `OPENAI_MODEL` | `gpt-5.6` | Model passed to the OpenAI Responses API |
| `EMBEDDING_MODEL` | `all-MiniLM-L6-v2` | Sentence Transformers model name or path |
| `CHUNK_SIZE` | `1000` | Approximate maximum chunk length in characters |
| `CHUNK_OVERLAP` | `150` | Desired sentence overlap between adjacent chunks |
| `MAX_CONTEXT_CHARS` | `20000` | Maximum text supplied to document-wide analysis |
| `MAX_UPLOAD_MB` | `20` | Backend PDF upload limit |
| `DEFAULT_TOP_K` | `5` | Intended retrieval default; the request schema currently also hardcodes 5 |

The example file also contains `BACKEND_URL`, but the Python and frontend source do not
currently read it. For a separately hosted frontend, set `VITE_API_URL` in the frontend build
environment instead. Vite exposes only variables prefixed with `VITE_`.

If `MAX_UPLOAD_MB` is changed, update the frontend's hardcoded 20 MB validation and display text
to keep both layers consistent.

## 11. Local installation

### Prerequisites

- A supported Python 3 installation with `venv` and `pip`
- Node.js and npm compatible with the locked frontend dependencies
- An OpenAI API key for generative features
- Internet access during initial dependency and embedding-model installation

### Backend setup on PowerShell

From the project root:

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and replace the placeholder `OPENAI_API_KEY`.

### Frontend setup

```powershell
cd frontend
npm install
```

For reproducible clean installations in CI, use `npm ci` with the committed lock file.

## 12. Running the application

Start the backend from the repository root:

```powershell
uvicorn backend.main:app --reload --port 8001
```

Start the frontend in a second terminal:

```powershell
cd frontend
npm run dev
```

Open:

- Frontend: `http://localhost:5173`
- API documentation: `http://localhost:8001/docs`
- Health check: `http://localhost:8001/api/health`

The embedding model may be downloaded the first time an upload is processed.

## 13. Frontend scripts

Run these commands in `frontend/`:

| Command | Purpose |
|---|---|
| `npm run dev` | Start the Vite development server on port 5173 |
| `npm run build` | Produce the optimized static site in `frontend/dist` |
| `npm run preview` | Locally preview the production build |

No lint or automated frontend test script is currently configured.

## 14. Production deployment

Build the static frontend:

```powershell
cd frontend
npm ci
$env:VITE_API_URL = "https://api.example.com"
npm run build
```

Deploy `frontend/dist` to a static hosting service. Run the backend from the repository root:

```powershell
pip install -r requirements.txt
uvicorn backend.main:app --host 0.0.0.0 --port 8001
```

Before public deployment:

- Add the deployed frontend origin to `allow_origins` in `backend/main.py`.
- Keep `.env` and API credentials out of source control.
- Use TLS at the hosting platform or reverse proxy.
- Add request-size controls and rate limiting at the proxy or API layer.
- Replace the in-memory store before using multiple backend workers.
- Add authentication and authorization if documents are user-specific or sensitive.
- Define retention and deletion policies before adding persistence.
- Monitor OpenAI errors, request latency, memory use, and token usage.

Because sessions are process-local, production should use one backend worker until shared
storage is implemented. Multiple workers can route a later analysis request to a process that
does not contain the requested `doc_id`.

## 15. Data lifecycle, privacy, and security

The backend does not explicitly save uploaded bytes to disk. It keeps extracted document data
in process memory. However, selected document text is sent to OpenAI when an analysis endpoint
is used:

- Question answering sends the top retrieved excerpts.
- Summary, keyword, FAQ, and entity requests send up to `MAX_CONTEXT_CHARS`.

Therefore, “no files stored” describes this application's storage behavior, not the policies of
external infrastructure or model providers. Deployment operators should review provider data
handling, proxy logs, crash dumps, hosting telemetry, and applicable privacy requirements.

Current security characteristics:

- No authentication or user ownership checks
- A random 32-character hexadecimal document identifier
- No session expiration or explicit deletion
- Local-development-only CORS origins
- Generic handling of unexpected errors
- No application-level rate limiting
- No malware scanning or PDF sandboxing

Anyone who obtains a valid `doc_id` and can access the API can invoke analysis for that
document. A multi-user deployment requires authenticated, per-user access control.

## 16. Performance and scaling considerations

- PDF extraction, embedding, FAISS indexing, and OpenAI calls are invoked from synchronous
  route handlers. FastAPI runs these handlers in its thread pool, but heavy concurrent loads
  still require capacity planning.
- The exact FAISS index is appropriate for the current single-document design. Larger,
  cross-document collections may need an approximate or managed vector database.
- Each document keeps cleaned text, chunks, embeddings, and an index in memory. There is no
  eviction policy, so memory use grows with every upload for the life of the process.
- Long-document analysis samples evenly distributed chunks rather than summarizing every
  section. Important details can be omitted.
- The first embedding operation includes model initialization and can be considerably slower.
- OpenAI calls have a 60-second timeout and no general retry/backoff policy for transient
  failures or rate limits.

## 17. Known limitations

- Scanned and image-only PDFs are unsupported because OCR is not implemented.
- Complex PDF layouts, tables, columns, formulas, and reading order may not extract correctly.
- Uploaded sessions are lost on restart and are not shared across workers.
- There is no automatic session expiration or backend delete endpoint.
- Generated content can contain model errors even though Q&A is context-constrained.
- Source page assignment is approximate for chunks spanning pages or repeated text.
- Retrieval always returns up to `top_k` chunks without a relevance threshold.
- User-provided `top_k` is not range-constrained.
- Structured model results are syntactically parsed but not normalized or deduplicated by the
  backend beyond what prompts request.
- There is no test suite, lint command, CI workflow, authentication layer, or database in the
  current repository.
- Backend upload limits and frontend validation can diverge if configuration changes.
- `DEFAULT_TOP_K` and `BACKEND_URL` are presently not effective runtime controls.

## 18. Troubleshooting

### “The analysis server is unavailable”

Confirm the backend is running on port 8001. In local development, confirm the Vite proxy is
active and the frontend was started with `npm run dev`.

### OpenAI key is reported as unconfigured

Create `.env` in the repository root, set a real `OPENAI_API_KEY`, and restart Uvicorn.
Configuration is evaluated when the backend modules are imported.

### Upload works but analysis fails

Upload/indexing does not require OpenAI. Check `/api/health`, the API logs, model name, API-key
permissions, quota, network access, and any returned 502 detail.

### A PDF is rejected as scanned

The PDF likely contains images rather than an extractable text layer. Run it through an OCR
tool before upload or add an OCR stage to `pdf_utils.py`.

### A document disappears

The backend may have restarted, reloaded after a code change, or the request may have reached a
different worker. Upload the file again. For durable sessions, implement shared persistence.

### CORS errors in production

Add the exact deployed frontend origin to the CORS allowlist in `backend/main.py`. Ensure
`VITE_API_URL` points to the public API origin when building the frontend.

### Embedding model fails to load

Confirm network access for the initial model download, available disk/memory, and compatibility
of the installed PyTorch/Sentence Transformers environment. A local model path can be supplied
through `EMBEDDING_MODEL`.

## 19. Suggested future improvements

1. Add automated unit and integration tests for cleanup, chunking, API validation, retrieval,
   and OpenAI response parsing.
2. Add OCR for scanned PDFs and layout-aware extraction for tables and multi-column pages.
3. Introduce authenticated users and enforce document ownership.
4. Add a delete endpoint, automatic expiration, and a bounded in-memory cache.
5. Move document metadata, source files, and vector indexes to shared persistent storage.
6. Add relevance thresholds and validate `top_k`.
7. Implement hierarchical summarization for documents larger than the context budget.
8. Use validated structured output schemas for all JSON-generating OpenAI calls.
9. Add retry/backoff, observability, cost tracking, and rate limiting.
10. Centralize frontend and backend limits so configuration cannot drift.
11. Add CI checks for backend tests, frontend tests, linting, and production builds.
12. Add streaming answers and cancellation for longer analysis requests.

## 20. Developer extension points

### Add a new analysis feature

1. Define request and response models in `backend/schemas.py`.
2. Add an OpenAI generation function in `backend/openai_client.py`.
3. Add a route in `backend/routes.py`.
4. Add an API call and UI state/rendering in `frontend/src/App.jsx`.
5. Add styles in `frontend/src/styles.css`.
6. Document the endpoint and add tests for successful and failing responses.

### Change the embedding model

Set `EMBEDDING_MODEL` before starting the backend. Existing document indexes cannot be mixed
with embeddings from another model; restart and re-upload documents after changing it.

### Replace the vector store

Keep the retriever's returned source shape (`chunk_id`, `text`, `page`, and `score`) stable to
avoid frontend changes. A persistent vector store should also associate every chunk with an
authenticated owner and document ID.

### Add persistent sessions

Separate document metadata, extracted content, and vector data from `DOCUMENT_STORE`. Implement
create, retrieve, expiration, and deletion operations behind a storage abstraction, then ensure
all routes authorize access before retrieval.
