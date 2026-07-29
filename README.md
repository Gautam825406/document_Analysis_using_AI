# PDF Document Analysis

Upload a PDF and get an AI-generated summary, ask questions about it (RAG), and extract
keywords, FAQs, and named entities.

**Pipeline:** Streamlit UI → FastAPI backend → PyMuPDF text extraction → text cleaning →
sentence-aware chunking → Sentence Transformers embeddings → FAISS vector search → retriever →
Groq LLM → Summary / Q&A / Keywords / FAQs / Entities.

## Setup

```bash
python -m venv venv
venv\Scripts\Activate.ps1      # Windows PowerShell
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and add your Groq API key (get one at https://console.groq.com):

```bash
copy .env.example .env
```

## Run

Start the backend (from the project root):

```bash
uvicorn backend.main:app --reload --port 8000
```

In a second terminal, start the frontend:

```bash
streamlit run frontend/app.py
```

Open http://localhost:8501, upload a PDF, and use the Summary / Q&A / Keywords / FAQs /
Entities tabs. API docs are available at http://localhost:8000/docs.

## Notes

- Documents are held in memory only; restarting the backend clears all uploaded sessions.
- Scanned/image-only PDFs (no extractable text) are not supported — OCR is out of scope.
- Default embedding model is `all-MiniLM-L6-v2`; default Groq model is `llama-3.1-8b-instant`.
  Both are configurable via `.env`.

# document_Analysis_using_AI
