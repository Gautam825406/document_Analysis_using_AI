# PDF Document Analysis

Upload a PDF and use AI to generate a summary, ask source-grounded questions, and extract
keywords, FAQs, and named entities.

**Pipeline:** React UI → FastAPI backend → PyMuPDF extraction → sentence-aware chunking →
Sentence Transformers embeddings → FAISS search → OpenAI Responses API → document insights.

## Setup

Create the Python environment and install backend dependencies:

```powershell
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and add your OpenAI API key:

```powershell
Copy-Item .env.example .env
```

Install the frontend dependencies:

```powershell
cd frontend
npm install
```

## Run

Start the backend from the project root:

```powershell
uvicorn backend.main:app --reload --port 8001
```

In a second terminal, start the React frontend:

```powershell
cd frontend
npm run dev
```

Open http://localhost:5173. API documentation is available at http://localhost:8001/docs.

## Notes

- Documents are held in memory only; restarting the backend clears uploaded sessions.
- Scanned/image-only PDFs are not supported because OCR is outside the current scope.
- The default embedding model is `all-MiniLM-L6-v2`.
- The default OpenAI model is `gpt-5.6`.
- Set `VITE_API_URL` when the frontend and API are hosted on different origins.
